"""Thermodynamic relations for a simplified turbofan cycle.

Units (SI throughout):
    temperature      K
    pressure         Pa
    mass flow        kg/s
    velocity         m/s
    work / power     W
    specific energy  J/kg

The module uses a calorically perfect gas model with two gas compositions
(cold air and hot combustion products).  cp is derived from gamma and R so
that the gas constant is thermodynamically consistent:

    cp = gamma * R / (gamma - 1)

This is a deliberate simplification: real gas properties vary with
temperature and composition.  See docs/MATHEMATICAL_MODEL.md.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Constants (SI)
# ---------------------------------------------------------------------------
R_AIR = 287.05          # J/(kg K) specific gas constant of dry air
R_HOT = 287.05          # J/(kg K) used for combustion products (simplification)
GAMMA_COLD = 1.4        # ratio of specific heats, cold section
GAMMA_HOT = 1.33        # ratio of specific heats, hot section
CP_COLD = GAMMA_COLD * R_AIR / (GAMMA_COLD - 1.0)      # ~1004.7 J/(kg K)
CP_HOT = GAMMA_HOT * R_HOT / (GAMMA_HOT - 1.0)         # ~1157.4 J/(kg K)
G0 = 9.80665            # m/s^2
ISA_SEA_LEVEL_T = 288.15
ISA_SEA_LEVEL_P = 101325.0


class ThermodynamicError(ValueError):
    """Raised when a requested operating point violates thermodynamic limits."""


def cp_from_gamma(gamma: float, gas_constant: float = R_AIR) -> float:
    if gamma <= 1.0:
        raise ThermodynamicError(f"gamma must exceed 1.0, got {gamma}")
    return gamma * gas_constant / (gamma - 1.0)


def isentropic_temperature_ratio(pressure_ratio: float, gamma: float) -> float:
    """T2/T1 for an isentropic compression with the given total pressure ratio."""
    _require_positive("pressure_ratio", pressure_ratio)
    return pressure_ratio ** ((gamma - 1.0) / gamma)


def isentropic_pressure_ratio(temperature_ratio: float, gamma: float) -> float:
    _require_positive("temperature_ratio", temperature_ratio)
    return temperature_ratio ** (gamma / (gamma - 1.0))


def compressor_outlet_temperature(
    t_in: float, pressure_ratio: float, efficiency: float
) -> float:
    """Total temperature after an adiabatic compressor with isentropic efficiency."""
    _require_positive("t_in", t_in)
    _require_positive("pressure_ratio", pressure_ratio)
    _require_efficiency(efficiency)
    ideal_ratio = isentropic_temperature_ratio(pressure_ratio, GAMMA_COLD)
    return t_in * (1.0 + (ideal_ratio - 1.0) / efficiency)


def compressor_specific_work(t_in: float, t_out: float, cp: float = CP_COLD) -> float:
    if t_out < t_in:
        raise ThermodynamicError("compressor outlet temperature below inlet")
    return cp * (t_out - t_in)


def turbine_outlet_temperature_from_work(
    t_in: float, work_specific: float, cp: float = CP_HOT
) -> float:
    """Turbine exit temperature for a required specific work extraction."""
    _require_positive("t_in", t_in)
    if work_specific < 0:
        raise ThermodynamicError("turbine work extraction must be positive")
    t_out = t_in - work_specific / cp
    if t_out <= 0:
        raise ThermodynamicError("turbine work extraction exceeds available enthalpy")
    return t_out


def turbine_pressure_ratio_from_temperature_ratio(
    temperature_ratio: float, efficiency: float
) -> float:
    """Total pressure ratio of a turbine given T_out/T_in and isentropic efficiency."""
    if not 0.0 < temperature_ratio < 1.0:
        raise ThermodynamicError(
            f"turbine temperature ratio must be in (0,1), got {temperature_ratio}"
        )
    _require_efficiency(efficiency)
    ideal_ratio = 1.0 - (1.0 - temperature_ratio) / efficiency
    if ideal_ratio <= 0.0:
        raise ThermodynamicError(
            "requested turbine work is incompatible with the stated efficiency"
        )
    # Expansion: pressure falls while temperature falls, so the turbine
    # pressure ratio is the inverse of the compression-form relation.
    return ideal_ratio ** (-GAMMA_HOT / (GAMMA_HOT - 1.0))


def turbine_temperature_drop_from_pressure_ratio(
    t_in: float, pressure_ratio: float, efficiency: float
) -> float:
    _require_positive("t_in", t_in)
    _require_positive("pressure_ratio", pressure_ratio)
    _require_efficiency(efficiency)
    ideal_ratio = isentropic_temperature_ratio(1.0 / pressure_ratio, GAMMA_HOT)
    return t_in * efficiency * (1.0 - ideal_ratio)


def fuel_air_ratio(
    t_in: float, t_out: float, efficiency: float, lhv: float, cp: float = CP_HOT
) -> float:
    """Stoichiometric-free fuel/air ratio from an energy balance on the burner."""
    _require_positive("t_in", t_in)
    _require_positive("lhv", lhv)
    if t_out <= t_in:
        raise ThermodynamicError("combustor outlet temperature must exceed inlet")
    _require_efficiency(efficiency)
    return cp * (t_out - t_in) / (efficiency * lhv)


def fuel_flow_for_temperature_rise(
    m_air: float, t_in: float, t_out: float, efficiency: float, lhv: float
) -> float:
    _require_positive("m_air", m_air)
    return m_air * fuel_air_ratio(t_in, t_out, efficiency, lhv)


def temperature_rise_for_fuel_flow(
    m_air: float, fuel_flow: float, efficiency: float, lhv: float, cp: float = CP_HOT
) -> float:
    _require_positive("m_air", m_air)
    if fuel_flow < 0:
        raise ThermodynamicError("fuel flow cannot be negative")
    return fuel_flow * efficiency * lhv / (m_air * cp)


# ---------------------------------------------------------------------------
# Flight conditions
# ---------------------------------------------------------------------------
def mach_to_velocity(mach: float, static_temperature: float) -> float:
    if mach < 0:
        raise ThermodynamicError("Mach number cannot be negative")
    return mach * math.sqrt(GAMMA_COLD * R_AIR * static_temperature)


def total_temperature(static_temperature: float, mach: float) -> float:
    if mach < 0:
        raise ThermodynamicError("Mach number cannot be negative")
    return static_temperature * (1.0 + 0.5 * (GAMMA_COLD - 1.0) * mach * mach)


def total_pressure(static_pressure: float, mach: float) -> float:
    if mach < 0:
        raise ThermodynamicError("Mach number cannot be negative")
    return static_pressure * (1.0 + 0.5 * (GAMMA_COLD - 1.0) * mach * mach) ** (
        GAMMA_COLD / (GAMMA_COLD - 1.0)
    )


@dataclass(frozen=True)
class AtmosphereState:
    altitude_m: float
    temperature_k: float
    pressure_pa: float
    density_kg_m3: float
    speed_of_sound_m_s: float


def standard_atmosphere(altitude_m: float) -> AtmosphereState:
    """ISA atmosphere from sea level to 20 km (troposphere + lower stratosphere)."""
    if altitude_m < -500.0 or altitude_m > 20000.0:
        raise ThermodynamicError("ISA model is valid between -500 m and 20000 m")
    if altitude_m <= 11000.0:
        temperature = ISA_SEA_LEVEL_T - 0.0065 * altitude_m
        pressure = ISA_SEA_LEVEL_P * (temperature / ISA_SEA_LEVEL_T) ** 5.25588
    else:
        temperature = 216.65
        pressure = 22632.06 * math.exp(
            -G0 * (altitude_m - 11000.0) / (R_AIR * temperature)
        )
    density = pressure / (R_AIR * temperature)
    return AtmosphereState(
        altitude_m=altitude_m,
        temperature_k=temperature,
        pressure_pa=pressure,
        density_kg_m3=density,
        speed_of_sound_m_s=math.sqrt(GAMMA_COLD * R_AIR * temperature),
    )


# ---------------------------------------------------------------------------
# Nozzles
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class NozzleResult:
    exit_temperature_k: float
    exit_pressure_pa: float
    exit_velocity_m_s: float
    choked: bool
    exit_area_m2: float
    pressure_thrust_n: float


def nozzle_expansion(
    total_temperature_k: float,
    total_pressure_pa: float,
    ambient_pressure_pa: float,
    mass_flow_kg_s: float,
    cp: float = CP_HOT,
    gamma: float = GAMMA_HOT,
    velocity_coefficient: float = 0.97,
    total_pressure_loss_fraction: float = 0.0,
) -> NozzleResult:
    """Convergent nozzle expansion with choked-flow detection.

    For an unchoked nozzle the flow expands fully to ambient pressure and the
    pressure-thrust term is zero.  For a choked nozzle the exit static pressure
    is above ambient and the pressure-thrust term is included.
    """
    _require_positive("total_temperature_k", total_temperature_k)
    _require_positive("total_pressure_pa", total_pressure_pa)
    _require_positive("ambient_pressure_pa", ambient_pressure_pa)
    _require_positive("mass_flow_kg_s", mass_flow_kg_s)
    if not 0.0 < velocity_coefficient <= 1.0:
        raise ThermodynamicError("velocity coefficient must be in (0, 1]")
    if not 0.0 <= total_pressure_loss_fraction < 0.5:
        raise ThermodynamicError("nozzle pressure loss fraction out of range")

    p_total = total_pressure_pa * (1.0 - total_pressure_loss_fraction)
    if p_total <= ambient_pressure_pa:
        # No positive pressure ratio available: no meaningful jet.
        raise ThermodynamicError(
            "nozzle total pressure is not above ambient pressure "
            f"({p_total:.1f} Pa <= {ambient_pressure_pa:.1f} Pa)"
        )

    critical_ratio = ((gamma + 1.0) / 2.0) ** (gamma / (gamma - 1.0))
    pressure_ratio = p_total / ambient_pressure_pa
    if pressure_ratio >= critical_ratio:
        exit_temperature = total_temperature_k * 2.0 / (gamma + 1.0)
        exit_pressure = p_total / critical_ratio
        ideal_velocity = math.sqrt(gamma * R_AIR * exit_temperature)
        choked = True
    else:
        exit_pressure = ambient_pressure_pa
        exit_temperature = total_temperature_k * (
            1.0
            - velocity_coefficient
            * (1.0 - (ambient_pressure_pa / p_total) ** ((gamma - 1.0) / gamma))
        )
        ideal_velocity = math.sqrt(
            max(2.0 * cp * (total_temperature_k - exit_temperature), 0.0)
        )
        choked = False

    exit_velocity = velocity_coefficient * ideal_velocity
    density = exit_pressure / (R_AIR * exit_temperature)
    area = mass_flow_kg_s / (density * exit_velocity) if exit_velocity > 0 else 0.0
    pressure_thrust = (exit_pressure - ambient_pressure_pa) * area
    return NozzleResult(
        exit_temperature_k=exit_temperature,
        exit_pressure_pa=exit_pressure,
        exit_velocity_m_s=exit_velocity,
        choked=choked,
        exit_area_m2=area,
        pressure_thrust_n=pressure_thrust,
    )


def _require_positive(name: str, value: float) -> None:
    if not math.isfinite(value) or value <= 0.0:
        raise ThermodynamicError(f"{name} must be positive, got {value!r}")


def _require_efficiency(value: float) -> None:
    if not math.isfinite(value) or not 0.0 < value <= 1.0:
        raise ThermodynamicError(f"efficiency must be in (0, 1], got {value!r}")
