"""Reference two-spool high-bypass turbofan cycle model.

Station numbering (SAE ARP755-style, simplified):

    0   freestream (far field)
    2   fan inlet (after inlet diffusion)
    13  fan outlet / bypass duct inlet
    25  fan core-stream outlet / HPC inlet
    3   HPC outlet / combustor inlet
    4   combustor outlet / HPT inlet
    45  HPT outlet / LPT inlet
    5   LPT outlet / core nozzle inlet (EGT station)
    9   core nozzle outlet
    19  bypass nozzle outlet

Everything returned by :meth:`EngineModel.solve` is a CALCULATED value.
The model is a generic, map-free reference engine and is not a representation
of any specific commercial engine.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

from core.combustion_model import model_combustor
from core.compressor_model import (
    corrected_mass_flow,
    model_compressor,
    pressure_ratio_from_speed,
)
from core.degradation_model import HealthParameters
from core.exhaust_model import ExhaustStream, model_bypass_nozzle, model_core_nozzle
from core.thermodynamics import (
    CP_COLD,
    CP_HOT,
    ThermodynamicError,
    mach_to_velocity,
    standard_atmosphere,
    total_pressure,
    total_temperature,
)
from core.turbine_model import model_turbine

STATION_DESCRIPTIONS = {
    "0": "Freestream (far field)",
    "2": "Fan inlet",
    "13": "Fan bypass outlet",
    "25": "Fan core-stream outlet / HPC inlet",
    "3": "Compressor (HPC) outlet",
    "4": "Combustor outlet",
    "45": "HPT outlet / LPT inlet",
    "5": "Turbine (LPT) outlet / EGT station",
    "9": "Core nozzle outlet",
    "19": "Bypass nozzle outlet",
}


class EngineLimitError(ThermodynamicError):
    """Raised when an operating point is outside the configured limits."""


@dataclass(frozen=True)
class EngineSpec:
    """Design-point specification of the reference engine (from engine_config.json)."""

    engine_id: str
    name: str
    disclaimer: str
    ambient_temperature_k: float
    ambient_pressure_pa: float
    mach: float
    fan_pressure_ratio: float
    fan_efficiency: float
    hpc_pressure_ratio: float
    hpc_efficiency: float
    combustor_pressure_loss: float
    combustor_efficiency: float
    t4_design_k: float
    hpt_efficiency: float
    lpt_efficiency: float
    bypass_ratio: float
    total_mass_flow_kg_s: float
    inlet_pressure_recovery: float
    nozzle_pressure_loss: float
    nozzle_velocity_coefficient: float
    bypass_duct_pressure_loss: float
    hp_spool_mech_efficiency: float
    lp_spool_mech_efficiency: float
    fuel_lhv_j_kg: float
    n1_design_rpm: float
    n2_design_rpm: float
    speed_pressure_exponent: float
    limits: dict[str, float]

    @classmethod
    def from_config(cls, config: dict[str, Any]) -> "EngineSpec":
        dp = config["design_point"]
        limits = {k: float(v) for k, v in config.get("limits", {}).items()}
        return cls(
            engine_id=str(config.get("engine_id", "REF-TF-01")),
            name=str(config.get("name", "Reference Turbofan")),
            disclaimer=str(config.get("disclaimer", "")),
            ambient_temperature_k=float(dp.get("ambient_temperature_K", 288.15)),
            ambient_pressure_pa=float(dp.get("ambient_pressure_Pa", 101325.0)),
            mach=float(dp.get("mach", 0.0)),
            fan_pressure_ratio=float(dp["fan_pressure_ratio"]),
            fan_efficiency=float(dp["fan_isentropic_efficiency"]),
            hpc_pressure_ratio=float(dp["hpc_pressure_ratio"]),
            hpc_efficiency=float(dp["hpc_isentropic_efficiency"]),
            combustor_pressure_loss=float(dp["combustor_pressure_loss_fraction"]),
            combustor_efficiency=float(dp["combustor_efficiency"]),
            t4_design_k=float(dp["turbine_inlet_temperature_K"]),
            hpt_efficiency=float(dp["hpt_isentropic_efficiency"]),
            lpt_efficiency=float(dp["lpt_isentropic_efficiency"]),
            bypass_ratio=float(dp["bypass_ratio"]),
            total_mass_flow_kg_s=float(dp["total_mass_flow_kg_s"]),
            inlet_pressure_recovery=float(dp.get("inlet_pressure_recovery", 0.99)),
            nozzle_pressure_loss=float(dp.get("nozzle_total_pressure_loss_fraction", 0.01)),
            nozzle_velocity_coefficient=float(dp.get("nozzle_velocity_coefficient", 0.97)),
            bypass_duct_pressure_loss=float(dp.get("bypass_duct_pressure_loss_fraction", 0.01)),
            hp_spool_mech_efficiency=float(dp.get("hp_spool_mechanical_efficiency", 0.99)),
            lp_spool_mech_efficiency=float(dp.get("lp_spool_mechanical_efficiency", 0.99)),
            fuel_lhv_j_kg=float(dp.get("fuel_lower_heating_value_J_kg", 43.0e6)),
            n1_design_rpm=float(dp.get("fan_design_speed_rpm", 3900.0)),
            n2_design_rpm=float(dp.get("core_design_speed_rpm", 14500.0)),
            speed_pressure_exponent=float(dp.get("speed_pressure_exponent", 1.5)),
            limits=limits,
        )


@dataclass(frozen=True)
class OperatingPoint:
    """Engine control inputs and flight condition.

    ``ambient_temperature_k`` / ``ambient_pressure_pa`` default to ISA at
    ``altitude_m`` (plus ``isa_deviation_k`` for temperature).
    """

    n1_pct: float = 100.0
    fuel_flow_kg_s: float = 0.8
    altitude_m: float = 0.0
    mach: float = 0.0
    ambient_temperature_k: float | None = None
    ambient_pressure_pa: float | None = None
    isa_deviation_k: float = 0.0
    health: HealthParameters = field(default_factory=HealthParameters)

    def resolved_ambient(self) -> tuple[float, float, float]:
        """Return (T_amb [K], P_amb [Pa], ISA temperature [K])."""
        isa = standard_atmosphere(self.altitude_m)
        t_amb = (
            self.ambient_temperature_k
            if self.ambient_temperature_k is not None
            else isa.temperature_k + self.isa_deviation_k
        )
        p_amb = (
            self.ambient_pressure_pa
            if self.ambient_pressure_pa is not None
            else isa.pressure_pa
        )
        return float(t_amb), float(p_amb), isa.temperature_k


@dataclass(frozen=True)
class EngineResult:
    operating_point: OperatingPoint
    # flight / ambient
    t_amb_k: float
    p_amb_kpa: float
    flight_velocity_m_s: float
    t0_k: float
    p0_pa: float
    # gas path stations
    t2_k: float
    p2_pa: float
    t13_k: float
    p13_pa: float
    t25_k: float
    p25_pa: float
    t3_k: float
    p3_pa: float
    t4_k: float
    p4_pa: float
    t45_k: float
    p45_pa: float
    t5_k: float
    p5_pa: float
    egt_k: float
    egt_bias_k: float
    # component pressure ratios
    fan_pressure_ratio: float
    hpc_pressure_ratio: float
    hpt_pressure_ratio: float
    lpt_pressure_ratio: float
    overall_pressure_ratio: float
    # flows and speeds
    m_total_kg_s: float
    m_core_kg_s: float
    m_bypass_kg_s: float
    m_fuel_kg_s: float
    m_fuel_commanded_kg_s: float
    m_gas_kg_s: float
    fuel_air_ratio: float
    n1_pct: float
    n1_rpm: float
    n2_pct: float
    n2_rpm: float
    # performance
    thrust_total_n: float
    thrust_core_n: float
    thrust_bypass_n: float
    gross_thrust_n: float
    ram_drag_n: float
    specific_thrust_n_s_per_kg: float
    tsfc_g_per_kn_s: float
    sfc_kg_per_n_s: float
    eta_thermal: float
    eta_propulsive: float | None
    eta_overall: float | None
    heat_input_w: float
    ke_added_w: float
    fan_power_w: float
    hpc_power_w: float
    egt_margin_k: float
    egt_limit_k: float
    flags: tuple[str, ...]
    core_stream: ExhaustStream
    bypass_stream: ExhaustStream
    health: HealthParameters

    # -------------------------------------------------------------- formatted
    @property
    def thrust_kn(self) -> float:
        return self.thrust_total_n / 1000.0

    @property
    def fuel_flow_kg_h(self) -> float:
        return self.m_fuel_kg_s * 3600.0

    def station_table(self) -> list[dict[str, Any]]:
        """Station-by-station total temperature and pressure (CALCULATED)."""
        rows = [
            ("0", "Freestream (after ram)", self.t0_k, self.p0_pa),
            ("2", "Fan inlet", self.t2_k, self.p2_pa),
            ("13", "Fan bypass outlet", self.t13_k, self.p13_pa),
            ("25", "HPC inlet (core stream)", self.t25_k, self.p25_pa),
            ("3", "Compressor outlet", self.t3_k, self.p3_pa),
            ("4", "Combustor outlet", self.t4_k, self.p4_pa),
            ("45", "HPT outlet", self.t45_k, self.p45_pa),
            ("5", "Turbine outlet (EGT)", self.t5_k, self.p5_pa),
            ("9", "Core nozzle exit (static)", self.core_stream.exit_temperature_k, self.core_stream.exit_pressure_pa),
            ("19", "Bypass nozzle exit (static)", self.bypass_stream.exit_temperature_k, self.bypass_stream.exit_pressure_pa),
        ]
        return [
            {
                "station": s,
                "description": d,
                "temperature_k": t,
                "temperature_c": t - 273.15,
                "pressure_pa": p,
                "pressure_kpa": p / 1000.0,
                "provenance": "CALCULATED",
            }
            for s, d, t, p in rows
        ]


class EngineModel:
    """Simplified, map-free two-spool turbofan cycle solver."""

    FLAG_DESCRIPTIONS = {
        "T4_LIMIT_MAX": "Turbine inlet temperature limit reached: commanded fuel flow is limited.",
        "T4_LIMIT_MIN": "Fuel flow below the minimum combustor temperature rise: fuel flow raised to minimum.",
        "CORE_NOZZLE_CHOKED": "Core nozzle is choked (exit pressure above ambient).",
        "BYPASS_NOZZLE_CHOKED": "Bypass nozzle is choked.",
        "BYPASS_NO_PRESSURE_RATIO": "Fan pressure rise is too low to produce a bypass jet.",
        "EGT_LIMIT_EXCEEDED": "Exhaust gas temperature above the configured limit.",
        "LOW_POWER": "Engine is operating below 40 % N1 (idle/approach regime).",
    }

    def __init__(self, config: dict[str, Any]):
        self.config = config
        self.spec = EngineSpec.from_config(config)
        self._numerics = config.get("numerics", {})
        self._check_spec()

    # -------------------------------------------------------------- validation
    def _check_spec(self) -> None:
        s = self.spec
        if s.n1_design_rpm <= 0 or s.n2_design_rpm <= 0:
            raise ValueError("design shaft speeds must be positive")
        if s.bypass_ratio < 0:
            raise ValueError("bypass ratio cannot be negative")
        if not 0.0 < s.inlet_pressure_recovery <= 1.0:
            raise ValueError("inlet pressure recovery must be in (0, 1]")
        if not 0.0 < s.combustor_efficiency <= 1.0:
            raise ValueError("combustor efficiency must be in (0, 1]")
        if not 0.0 < s.fan_efficiency <= 1.0 or not 0.0 < s.hpc_efficiency <= 1.0:
            raise ValueError("compressor efficiencies must be in (0, 1]")
        if not 0.0 < s.hpt_efficiency <= 1.0 or not 0.0 < s.lpt_efficiency <= 1.0:
            raise ValueError("turbine efficiencies must be in (0, 1]")
        if s.fan_pressure_ratio < 1.0 or s.hpc_pressure_ratio < 1.0:
            raise ValueError("component pressure ratios must be >= 1")

    def _limits(self) -> dict[str, float]:
        return self.spec.limits

    def validate_operating_point(self, op: OperatingPoint) -> None:
        lim = self._limits()
        if not math.isfinite(op.n1_pct):
            raise EngineLimitError("N1 must be a finite number")
        if not lim.get("n1_pct_min", 25.0) <= op.n1_pct <= lim.get("n1_pct_max", 105.0):
            raise EngineLimitError(
                f"N1 = {op.n1_pct:.1f} % is outside the allowed range "
                f"[{lim.get('n1_pct_min', 25.0):.0f}, {lim.get('n1_pct_max', 105.0):.0f}] %"
            )
        if not lim.get("mach_min", 0.0) <= op.mach <= lim.get("mach_max", 0.9):
            raise EngineLimitError(f"Mach {op.mach:.2f} is outside the allowed flight envelope")
        if not lim.get("altitude_m_min", -500.0) <= op.altitude_m <= lim.get("altitude_m_max", 12500.0):
            raise EngineLimitError(
                f"altitude {op.altitude_m:.0f} m is outside the allowed range "
                f"[{lim.get('altitude_m_min', -500.0):.0f}, {lim.get('altitude_m_max', 12500.0):.0f}] m"
            )
        t_amb, p_amb, _ = op.resolved_ambient()
        if not lim.get("ambient_temperature_K_min", 220.0) <= t_amb <= lim.get("ambient_temperature_K_max", 330.0):
            raise EngineLimitError(
                f"ambient temperature {t_amb:.1f} K is outside the allowed range"
            )
        if not lim.get("ambient_pressure_Pa_min", 15000.0) <= p_amb <= lim.get("ambient_pressure_Pa_max", 110000.0):
            raise EngineLimitError(
                f"ambient pressure {p_amb:.0f} Pa is outside the allowed range"
            )
        if not math.isfinite(op.fuel_flow_kg_s):
            raise EngineLimitError("fuel flow must be a finite number")
        if not lim.get("fuel_flow_kg_s_min", 0.05) <= op.fuel_flow_kg_s <= lim.get("fuel_flow_kg_s_max", 2.0):
            raise EngineLimitError(
                f"fuel flow {op.fuel_flow_kg_s:.3f} kg/s is outside the allowed range "
                f"[{lim.get('fuel_flow_kg_s_min', 0.05):.2f}, {lim.get('fuel_flow_kg_s_max', 2.0):.2f}] kg/s"
            )

    # -------------------------------------------------------------------- core
    def solve(self, op: OperatingPoint) -> EngineResult:
        """Solve the turbofan cycle for the given operating point."""
        self.validate_operating_point(op)
        spec = self.spec
        lim = self._limits()
        health = op.health
        flags: list[str] = []

        # ---- ambient and inlet (stations 0 and 2) -------------------------
        t_amb, p_amb, _ = op.resolved_ambient()
        v0 = mach_to_velocity(op.mach, t_amb)
        t0 = total_temperature(t_amb, op.mach)
        p0 = total_pressure(p_amb, op.mach)
        t2 = t0
        p2 = p0 * spec.inlet_pressure_recovery

        # ---- fan: station 2 -> 13 (all airflow) ----------------------------
        fan_pr = pressure_ratio_from_speed(
            spec.fan_pressure_ratio, op.n1_pct, spec.speed_pressure_exponent
        )
        eta_fan = spec.fan_efficiency * health.eta_fan_mult
        eta_hpc = spec.hpc_efficiency * health.eta_hpc_mult
        if not 0.0 < eta_fan <= 1.0 or not 0.0 < eta_hpc <= 1.0:
            raise EngineLimitError(
                "compressor efficiency multipliers drive isentropic efficiency above 1.0 or to zero"
            )

        m_total = corrected_mass_flow(
            spec.total_mass_flow_kg_s, op.n1_pct, t2, p2
        ) * health.core_flow_mult
        if m_total <= 0:
            raise EngineLimitError("computed fan mass flow is not positive")

        fan = model_compressor(
            station_in="2",
            station_out="13",
            mass_flow_kg_s=m_total,
            temperature_in_k=t2,
            pressure_in_pa=p2,
            pressure_ratio=fan_pr,
            isentropic_efficiency=eta_fan,
            corrected_speed_pct=op.n1_pct,
            degradation_factor=health.eta_fan_mult,
        )
        t13, p13 = fan.temperature_out_k, fan.pressure_out_pa
        m_core = m_total / (1.0 + spec.bypass_ratio)
        m_bypass = m_total - m_core

        # ---- high-pressure compressor: station 25 -> 3 ---------------------
        t25 = t13
        p25 = p13 * (1.0 - spec.bypass_duct_pressure_loss)
        hpc_pr = pressure_ratio_from_speed(
            spec.hpc_pressure_ratio, op.n1_pct, spec.speed_pressure_exponent
        )
        hpc = model_compressor(
            station_in="25",
            station_out="3",
            mass_flow_kg_s=m_core,
            temperature_in_k=t25,
            pressure_in_pa=p25,
            pressure_ratio=hpc_pr,
            isentropic_efficiency=eta_hpc,
            corrected_speed_pct=op.n1_pct,
            degradation_factor=health.eta_hpc_mult,
        )
        t3, p3 = hpc.temperature_out_k, hpc.pressure_out_pa

        # ---- combustor: station 3 -> 4 -------------------------------------
        eta_b = spec.combustor_efficiency * health.combustor_eff_mult
        if not 0.0 < eta_b <= 1.0:
            raise EngineLimitError("combustor efficiency multiplier is out of range")
        burner_dp = spec.combustor_pressure_loss + health.burner_dp_add
        combustor = model_combustor(
            station_in="3",
            station_out="4",
            mass_air_kg_s=m_core,
            temperature_in_k=t3,
            pressure_in_pa=p3,
            commanded_fuel_flow_kg_s=op.fuel_flow_kg_s,
            combustion_efficiency=eta_b,
            fuel_lhv_j_kg=spec.fuel_lhv_j_kg,
            pressure_loss_fraction=burner_dp,
            t4_min_k=lim.get("turbine_inlet_temperature_min_K", 900.0),
            t4_max_k=lim.get("turbine_inlet_temperature_max_K", 1850.0),
            minimum_rise_k=lim.get("minimum_turbine_inlet_over_compressor_outlet_K", 60.0),
        )
        t4, p4 = combustor.temperature_out_k, combustor.pressure_out_pa
        m_fuel = combustor.fuel_flow_kg_s
        m_gas = m_core + m_fuel
        flags.extend(combustor.flags)

        # ---- high-pressure turbine: station 4 -> 45 (drives HPC) -----------
        eta_hpt = spec.hpt_efficiency * health.eta_hpt_mult
        eta_lpt = spec.lpt_efficiency * health.eta_lpt_mult
        if not 0.0 < eta_hpt <= 1.0 or not 0.0 < eta_lpt <= 1.0:
            raise EngineLimitError(
                "turbine efficiency multipliers drive isentropic efficiency above 1.0 or to zero"
            )
        try:
            hpt = model_turbine(
                station_in="4",
                station_out="45",
                mass_flow_kg_s=m_gas,
                temperature_in_k=t4,
                pressure_in_pa=p4,
                required_shaft_power_w=hpc.power_w,
                isentropic_efficiency=eta_hpt,
                mechanical_efficiency=spec.hp_spool_mech_efficiency,
                degradation_factor=health.eta_hpt_mult,
            )
        except ThermodynamicError as exc:
            raise EngineLimitError(f"HPT work balance failed: {exc}") from exc
        t45, p45 = hpt.temperature_out_k, hpt.pressure_out_pa

        # ---- low-pressure turbine: station 45 -> 5 (drives fan) ------------
        try:
            lpt = model_turbine(
                station_in="45",
                station_out="5",
                mass_flow_kg_s=m_gas,
                temperature_in_k=t45,
                pressure_in_pa=p45,
                required_shaft_power_w=fan.power_w,
                isentropic_efficiency=eta_lpt,
                mechanical_efficiency=spec.lp_spool_mech_efficiency,
                degradation_factor=health.eta_lpt_mult,
                minimum_exit_temperature_k=lim.get("minimum_exit_to_inlet_temperature_K", 5.0) + t2,
            )
        except ThermodynamicError as exc:
            raise EngineLimitError(f"LPT work balance failed: {exc}") from exc
        t5, p5 = lpt.temperature_out_k, lpt.pressure_out_pa

        # ---- nozzles --------------------------------------------------------
        try:
            core_stream = model_core_nozzle(
                t5_k=t5,
                p5_pa=p5,
                ambient_pressure_pa=p_amb,
                mass_air_kg_s=m_core,
                fuel_flow_kg_s=m_fuel,
                flight_velocity_m_s=v0,
                velocity_coefficient=spec.nozzle_velocity_coefficient,
                total_pressure_loss_fraction=spec.nozzle_pressure_loss,
            )
        except ThermodynamicError as exc:
            raise EngineLimitError(f"core nozzle could not be solved: {exc}") from exc
        bypass_stream = model_bypass_nozzle(
            t13_k=t13,
            p13_pa=p13,
            ambient_pressure_pa=p_amb,
            mass_flow_kg_s=m_bypass,
            flight_velocity_m_s=v0,
            velocity_coefficient=spec.nozzle_velocity_coefficient,
            total_pressure_loss_fraction=spec.bypass_duct_pressure_loss + spec.nozzle_pressure_loss,
        )
        flags.extend(core_stream.flags)
        flags.extend(bypass_stream.flags)

        # ---- performance synthesis -----------------------------------------
        thrust_core = core_stream.net_thrust_n
        thrust_bypass = bypass_stream.net_thrust_n
        thrust_total = thrust_core + thrust_bypass
        gross_thrust = (
            core_stream.momentum_thrust_n
            + core_stream.pressure_thrust_n
            + bypass_stream.momentum_thrust_n
            + bypass_stream.pressure_thrust_n
        )
        ram_drag = core_stream.ram_drag_n + bypass_stream.ram_drag_n

        egt = t5 + health.egt_bias_k
        egt_limit = lim.get("exhaust_gas_temperature_max_K", 1250.0)
        if egt > egt_limit:
            flags.append("EGT_LIMIT_EXCEEDED")
        if op.n1_pct < 40.0:
            flags.append("LOW_POWER")

        heat_input = m_fuel * eta_b * spec.fuel_lhv_j_kg
        # Useful propulsive power + kinetic energy left in the jets.
        jet_waste = 0.5 * (
            core_stream.mass_flow_exit_kg_s * (core_stream.exit_velocity_m_s - v0) ** 2
            + bypass_stream.mass_flow_exit_kg_s * (bypass_stream.exit_velocity_m_s - v0) ** 2
        )
        ke_added = thrust_total * v0 + jet_waste
        if heat_input > 0:
            eta_thermal = ke_added / heat_input
        else:
            eta_thermal = float("nan")
        if v0 > 0.1 and ke_added > 0:
            eta_propulsive: float | None = thrust_total * v0 / ke_added
            eta_overall: float | None = thrust_total * v0 / heat_input if heat_input > 0 else None
        else:
            eta_propulsive = None
            eta_overall = None

        if thrust_total > 0:
            sfc = m_fuel / thrust_total
            tsfc = sfc * 1.0e6  # g/(kN s)
        else:
            sfc = float("nan")
            tsfc = float("nan")

        n1_rpm = spec.n1_design_rpm * (op.n1_pct / 100.0) * math.sqrt(t2 / 288.15 if t2 > 0 else 1.0)
        n2_pct = op.n1_pct
        n2_rpm = spec.n2_design_rpm * (n2_pct / 100.0) * math.sqrt(t25 / 288.15 if t25 > 0 else 1.0)

        return EngineResult(
            operating_point=op,
            t_amb_k=t_amb,
            p_amb_kpa=p_amb / 1000.0,
            flight_velocity_m_s=v0,
            t0_k=t0,
            p0_pa=p0,
            t2_k=t2,
            p2_pa=p2,
            t13_k=t13,
            p13_pa=p13,
            t25_k=t25,
            p25_pa=p25,
            t3_k=t3,
            p3_pa=p3,
            t4_k=t4,
            p4_pa=p4,
            t45_k=t45,
            p45_pa=p45,
            t5_k=t5,
            p5_pa=p5,
            egt_k=egt,
            egt_bias_k=health.egt_bias_k,
            fan_pressure_ratio=fan_pr,
            hpc_pressure_ratio=hpc_pr,
            hpt_pressure_ratio=hpt.pressure_ratio,
            lpt_pressure_ratio=lpt.pressure_ratio,
            overall_pressure_ratio=p3 / p2,
            m_total_kg_s=m_total,
            m_core_kg_s=m_core,
            m_bypass_kg_s=m_bypass,
            m_fuel_kg_s=m_fuel,
            m_fuel_commanded_kg_s=op.fuel_flow_kg_s,
            m_gas_kg_s=m_gas,
            fuel_air_ratio=combustor.fuel_air_ratio,
            n1_pct=op.n1_pct,
            n1_rpm=n1_rpm,
            n2_pct=n2_pct,
            n2_rpm=n2_rpm,
            thrust_total_n=thrust_total,
            thrust_core_n=thrust_core,
            thrust_bypass_n=thrust_bypass,
            gross_thrust_n=gross_thrust,
            ram_drag_n=ram_drag,
            specific_thrust_n_s_per_kg=thrust_total / m_total,
            tsfc_g_per_kn_s=tsfc,
            sfc_kg_per_n_s=sfc,
            eta_thermal=eta_thermal,
            eta_propulsive=eta_propulsive,
            eta_overall=eta_overall,
            heat_input_w=heat_input,
            ke_added_w=ke_added,
            fan_power_w=fan.power_w,
            hpc_power_w=hpc.power_w,
            egt_margin_k=egt_limit - egt,
            egt_limit_k=egt_limit,
            flags=tuple(dict.fromkeys(flags)),
            core_stream=core_stream,
            bypass_stream=bypass_stream,
            health=health,
        )

    # ------------------------------------------------------------- conveniences
    def design_point(self, health: HealthParameters | None = None) -> EngineResult:
        """Solve the sea-level static design point at T4_design (via fuel solve)."""
        spec = self.spec
        health = health or HealthParameters()
        fuel = self.fuel_flow_for_t4(spec.t4_design_k, self.design_operating_point(health))
        op = replace(self.design_operating_point(health), fuel_flow_kg_s=fuel)
        return self.solve(op)

    def design_operating_point(self, health: HealthParameters | None = None) -> OperatingPoint:
        spec = self.spec
        return OperatingPoint(
            n1_pct=100.0,
            fuel_flow_kg_s=spec.total_mass_flow_kg_s * 0.005,
            altitude_m=0.0,
            mach=spec.mach,
            ambient_temperature_k=spec.ambient_temperature_k,
            ambient_pressure_pa=spec.ambient_pressure_pa,
            health=health or HealthParameters(),
        )

    def fuel_flow_for_t4(self, target_t4_k: float, op: OperatingPoint) -> float:
        """Invert the combustor energy balance: fuel flow that yields target T4.

        Uses the same compressor-outlet state as :meth:`solve`, so this is a
        closed-form calculation (no iteration needed) that respects T4 limits.
        """
        spec = self.spec
        health = op.health
        t_amb, p_amb, _ = op.resolved_ambient()
        t0 = total_temperature(t_amb, op.mach)
        p0 = total_pressure(p_amb, op.mach)
        t2 = t0
        p2 = p0 * spec.inlet_pressure_recovery
        fan_pr = pressure_ratio_from_speed(spec.fan_pressure_ratio, op.n1_pct, spec.speed_pressure_exponent)
        hpc_pr = pressure_ratio_from_speed(spec.hpc_pressure_ratio, op.n1_pct, spec.speed_pressure_exponent)
        eta_fan = spec.fan_efficiency * health.eta_fan_mult
        eta_hpc = spec.hpc_efficiency * health.eta_hpc_mult
        m_total = corrected_mass_flow(spec.total_mass_flow_kg_s, op.n1_pct, t2, p2) * health.core_flow_mult
        fan = model_compressor("2", "13", m_total, t2, p2, fan_pr, eta_fan, op.n1_pct, health.eta_fan_mult)
        p25 = fan.pressure_out_pa * (1.0 - spec.bypass_duct_pressure_loss)
        hpc = model_compressor(
            "25", "3", m_total / (1.0 + spec.bypass_ratio), fan.temperature_out_k, p25,
            hpc_pr, eta_hpc, op.n1_pct, health.eta_hpc_mult,
        )
        eta_b = spec.combustor_efficiency * health.combustor_eff_mult
        lim = self._limits()
        target = min(max(target_t4_k, lim.get("turbine_inlet_temperature_min_K", 900.0)),
                     lim.get("turbine_inlet_temperature_max_K", 1850.0))
        target = max(target, hpc.temperature_out_k + lim.get("minimum_turbine_inlet_over_compressor_outlet_K", 60.0))
        fuel = (
            hpc.mass_flow_kg_s * CP_HOT * (target - hpc.temperature_out_k)
            / (eta_b * spec.fuel_lhv_j_kg)
        )
        return max(fuel, 0.0)

    def operating_envelope(self) -> dict[str, tuple[float, float]]:
        """Return the configured control ranges for the GUI."""
        lim = self._limits()
        return {
            "n1_pct": (lim.get("n1_pct_min", 25.0), lim.get("n1_pct_max", 105.0)),
            "fuel_flow_kg_s": (lim.get("fuel_flow_kg_s_min", 0.05), lim.get("fuel_flow_kg_s_max", 2.0)),
            "mach": (lim.get("mach_min", 0.0), lim.get("mach_max", 0.9)),
            "altitude_m": (lim.get("altitude_m_min", -500.0), lim.get("altitude_m_max", 12500.0)),
            "ambient_temperature_K": (lim.get("ambient_temperature_K_min", 220.0), lim.get("ambient_temperature_K_max", 330.0)),
            "ambient_pressure_Pa": (lim.get("ambient_pressure_Pa_min", 15000.0), lim.get("ambient_pressure_Pa_max", 110000.0)),
            "compressor_efficiency": (lim.get("compressor_efficiency_min", 0.70), lim.get("compressor_efficiency_max", 1.0)),
            "turbine_efficiency": (lim.get("turbine_efficiency_min", 0.70), lim.get("turbine_efficiency_max", 1.0)),
        }
