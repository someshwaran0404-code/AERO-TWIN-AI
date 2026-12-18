"""Digital twin engine: thermodynamic cycle + degradation + virtual sensors.

A :class:`TwinEngine` evaluates the reference turbofan model for a set of
simulation controls, compares the result with the healthy baseline at the same
operating point, and produces *virtual sensor readings*.  Every value produced
here is SIMULATED or CALCULATED - never a real aircraft measurement.
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np

from core.degradation_model import DegradationModel, FAULT_LIBRARY, HealthParameters
from core.engine_model import EngineLimitError, EngineModel, EngineResult, OperatingPoint
from core.performance_calculator import PerformanceCalculator
from config.settings import load_engine_config
from core.thermodynamics import ThermodynamicError
from digital_twin.twin_state import SensorReading, TwinControls, TwinSnapshot

# key, label, unit, group
VIRTUAL_SENSOR_SPECS: list[tuple[str, str, str, str]] = [
    ("EGT", "EGT (LPT outlet T50)", "K", "temperature"),
    ("T3", "HPC outlet temperature", "K", "temperature"),
    ("T4", "Turbine inlet temperature", "K", "temperature"),
    ("T45", "HPT outlet temperature", "K", "temperature"),
    ("T25", "HPC inlet temperature", "K", "temperature"),
    ("T2", "Fan inlet temperature", "K", "temperature"),
    ("OIL_T", "Oil temperature", "K", "oil"),
    ("P3", "HPC outlet pressure", "kPa", "pressure"),
    ("P5", "LPT outlet pressure", "kPa", "pressure"),
    ("P13", "Bypass duct pressure", "kPa", "pressure"),
    ("OIL_P", "Oil pressure", "Pa", "oil"),
    ("N1_RPM", "Fan (LP spool) speed", "rpm", "speed"),
    ("N2_RPM", "Core (HP spool) speed", "rpm", "speed"),
    ("N1_PCT", "N1 corrected", "%", "speed"),
    ("FUEL", "Fuel flow", "kg/s", "performance"),
    ("THRUST", "Net thrust", "kN", "performance"),
    ("VIB", "Vibration (RMS)", "mm/s", "vibration"),
]
SENSOR_SPEC_BY_KEY = {key: {"label": label, "unit": unit, "group": group} for key, label, unit, group in VIRTUAL_SENSOR_SPECS}

MEASURED_SENSOR_KEYS = (
    "EGT", "T3", "T45", "T25", "T2", "OIL_T", "P3", "P5", "P13", "OIL_P",
    "N1_RPM", "N2_RPM", "N1_PCT", "FUEL", "THRUST", "VIB",
)
CALCULATED_SENSOR_KEYS = ("T4",)

BASELINE_NOISE_FLOOR = 0.0015


def synthesize_sensor_readings(
    result: EngineResult,
    health: HealthParameters,
    rng: np.random.Generator,
    thrust_kn: float | None = None,
) -> dict[str, SensorReading]:
    """Produce noisy virtual sensor readings from a solved cycle (SIMULATED)."""
    noise = max(float(health.noise_level), BASELINE_NOISE_FLOOR)
    n1_frac = float(result.n1_pct) / 100.0

    def noisy(value: float, relative: float | None = None) -> float:
        rel = noise if relative is None else relative
        return float(value * (1.0 + rng.normal(0.0, rel)))

    values: dict[str, tuple[float, str]] = {
        "EGT": (noisy(result.egt_k), "SIMULATED (virtual sensor, includes EGT bias)"),
        "T3": (noisy(result.t3_k), "SIMULATED (virtual sensor)"),
        "T4": (float(result.t4_k), "CALCULATED (cycle temperature, not directly measured)"),
        "T45": (noisy(result.t45_k), "SIMULATED (virtual sensor)"),
        "T25": (noisy(result.t25_k), "SIMULATED (virtual sensor)"),
        "T2": (noisy(result.t2_k), "SIMULATED (virtual sensor)"),
        "OIL_T": (noisy(330.0 + 55.0 * n1_frac + 0.035 * (result.t45_k - 900.0) + health.vibration_add_mm_s * 2.0), "SIMULATED (synthetic oil model)"),
        "P3": (noisy(result.p3_pa / 1000.0), "SIMULATED (virtual sensor)"),
        "P5": (noisy(result.p5_pa / 1000.0), "SIMULATED (virtual sensor)"),
        "P13": (noisy(result.p13_pa / 1000.0), "SIMULATED (virtual sensor)"),
        "OIL_P": (noisy(185000.0 + 165000.0 * n1_frac - health.vibration_add_mm_s * 2500.0), "SIMULATED (synthetic oil model)"),
        "N1_RPM": (noisy(result.n1_rpm), "SIMULATED (virtual sensor)"),
        "N2_RPM": (noisy(result.n2_rpm), "SIMULATED (virtual sensor)"),
        "N1_PCT": (float(result.n1_pct), "SIMULATED (control input)"),
        "FUEL": (noisy(result.m_fuel_kg_s), "SIMULATED (virtual sensor)"),
        "THRUST": (noisy(result.thrust_kn if thrust_kn is None else thrust_kn), "SIMULATED (virtual sensor)"),
        "VIB": (
            max(0.0, 0.90 + health.vibration_add_mm_s + rng.normal(0.0, 0.10 + 0.6 * noise)),
            "SIMULATED (synthetic vibration model)",
        ),
    }
    readings: dict[str, SensorReading] = {}
    for key, label, unit, group in VIRTUAL_SENSOR_SPECS:
        value, provenance = values[key]
        readings[key] = SensorReading(
            key=key, label=label, unit=unit, value=float(value), group=group, provenance=provenance
        )
    return readings


class TwinEngine:
    """Digital twin of the generic reference turbofan (SIMULATED)."""

    def __init__(self, engine_config: dict[str, Any] | None = None, seed: int = 42):
        self.config = engine_config or load_engine_config()
        self.engine = EngineModel(self.config)
        self.calculator = PerformanceCalculator(self.engine)
        self.degradation = DegradationModel(self.config)
        self.limits = self.engine.spec.limits
        self.seed = int(seed)
        self.rng = np.random.default_rng(self.seed)

    # ------------------------------------------------------------------ faults
    def set_fault(self, fault: str, severity: float) -> None:
        self.degradation.set_fault(fault, severity)

    def set_faults(self, faults: dict[str, float]) -> None:
        self.degradation.set_faults(faults)

    def clear_faults(self) -> None:
        self.degradation.clear()

    def reset(self) -> None:
        self.degradation.clear()
        self.rng = np.random.default_rng(self.seed)

    def step_degradation(self, dt_s: float) -> None:
        self.degradation.step(dt_s)

    # ---------------------------------------------------------------- helpers
    def _fuel_limits(self) -> tuple[float, float]:
        return (
            float(self.limits.get("fuel_flow_kg_s_min", 0.05)),
            float(self.limits.get("fuel_flow_kg_s_max", 2.0)),
        )

    def operating_point(self, controls: TwinControls, n1_pct_actual: float, health: HealthParameters) -> tuple[OperatingPoint, float, bool]:
        """Build the engine operating point; returns (op, fuel_flow, fuel_limited)."""
        fmin, fmax = self._fuel_limits()
        base = OperatingPoint(
            n1_pct=float(n1_pct_actual),
            fuel_flow_kg_s=float(controls.fuel_flow_kg_s),
            altitude_m=float(controls.altitude_m),
            mach=float(controls.mach),
            ambient_temperature_k=controls.ambient_temperature_k,
            ambient_pressure_pa=controls.ambient_pressure_pa,
            isa_deviation_k=float(controls.isa_deviation_k),
            health=health,
        )
        if controls.auto_fuel:
            fuel = self.engine.fuel_flow_for_t4(float(controls.t4_target_k), base)
            fuel = float(np.clip(fuel, fmin, fmax))
            limited = fuel >= fmax - 1e-12
            return replace(base, fuel_flow_kg_s=fuel), fuel, limited
        fuel = float(np.clip(controls.fuel_flow_kg_s, fmin, fmax))
        limited = abs(fuel - controls.fuel_flow_kg_s) > 1e-12
        return replace(base, fuel_flow_kg_s=fuel), fuel, limited

    # ---------------------------------------------------------------- compute
    def compute(
        self,
        controls: TwinControls,
        n1_pct_actual: float | None = None,
        time_s: float = 0.0,
        cycle: int = 0,
    ) -> TwinSnapshot:
        """Solve the cycle and assemble a full twin snapshot (SIMULATED)."""
        n1 = float(controls.n1_target_pct if n1_pct_actual is None else n1_pct_actual)
        health = self.degradation.health_parameters().with_manual_efficiencies(
            controls.compressor_efficiency_mult, controls.turbine_efficiency_mult
        )
        op, fuel_cmd, fuel_limited = self.operating_point(controls, n1, health)
        try:
            result = self.engine.solve(op)
        except ThermodynamicError as exc:
            raise EngineLimitError(str(exc)) from exc

        baseline: EngineResult | None
        try:
            baseline = self.engine.solve(replace(op, health=HealthParameters()))
        except ThermodynamicError:
            baseline = None

        metrics = self.calculator.calculate(result)
        baseline_metrics = self.calculator.calculate(baseline) if baseline is not None else None
        readings = synthesize_sensor_readings(result, health, self.rng)

        component_health = {
            "fan": float(health.eta_fan_mult),
            "lpc": float(health.eta_fan_mult),
            "hpc": float(health.eta_hpc_mult),
            "combustor": float(min(1.0, health.combustor_eff_mult, 1.0 - health.burner_dp_add)),
            "hpt": float(health.eta_hpt_mult),
            "lpt": float(health.eta_lpt_mult),
        }
        faults = tuple(
            {
                "fault": f.fault,
                "label": f.label,
                "kind": FAULT_LIBRARY[f.fault]["kind"],
                "severity": float(f.severity),
            }
            for f in self.degradation.active_faults()
        )
        flags = list(result.flags)
        if fuel_limited:
            flags.append("FUEL_COMMAND_LIMITED")
        if controls.auto_fuel and fuel_limited:
            flags.append("AUTO_FUEL_SCHEDULE_AT_LIMIT")

        return TwinSnapshot(
            time_s=float(time_s),
            cycle=int(cycle),
            controls=controls,
            n1_pct_actual=n1,
            n1_pct_target=float(controls.n1_target_pct),
            result=result,
            metrics=metrics,
            baseline=baseline,
            baseline_metrics=None,
            sensor_readings=readings,
            component_health=component_health,
            fault_labels=tuple(f["label"] for f in faults),
            faults=faults,
            flags=tuple(dict.fromkeys(flags)),
            provenance="SIMULATED",
        )

    def baseline_at(self, controls: TwinControls, n1_pct_actual: float) -> EngineResult:
        """Solve the all-healthy engine at the given controls (for comparisons)."""
        op, _, _ = self.operating_point(controls, n1_pct_actual, HealthParameters())
        return self.engine.solve(op)


def default_controls(engine: EngineModel) -> TwinControls:
    """Initial, physically valid simulation controls for the reference engine."""
    return TwinControls(
        n1_target_pct=88.0, altitude_m=0.0, mach=0.0, isa_deviation_k=0.0,
        auto_fuel=True, t4_target_k=1650.0, fuel_flow_kg_s=0.60,
        compressor_efficiency_mult=1.0, turbine_efficiency_mult=1.0,
    )
