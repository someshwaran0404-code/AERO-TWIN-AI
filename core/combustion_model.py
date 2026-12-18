"""Combustor model: pressure loss, fuel-air ratio and T4 limiting."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.thermodynamics import (
    CP_HOT,
    ThermodynamicError,
    temperature_rise_for_fuel_flow,
)


@dataclass(frozen=True)
class CombustorResult:
    station_in: str
    station_out: str
    mass_air_kg_s: float
    fuel_flow_kg_s: float
    commanded_fuel_flow_kg_s: float
    fuel_air_ratio: float
    temperature_in_k: float
    temperature_out_k: float
    pressure_in_pa: float
    pressure_out_pa: float
    pressure_loss_fraction: float
    combustion_efficiency: float
    heat_release_w: float
    flags: tuple[str, ...] = field(default_factory=tuple)

    @property
    def temperature_rise_k(self) -> float:
        return self.temperature_out_k - self.temperature_in_k


def model_combustor(
    station_in: str,
    station_out: str,
    mass_air_kg_s: float,
    temperature_in_k: float,
    pressure_in_pa: float,
    commanded_fuel_flow_kg_s: float,
    combustion_efficiency: float,
    fuel_lhv_j_kg: float,
    pressure_loss_fraction: float,
    t4_min_k: float,
    t4_max_k: float,
    minimum_rise_k: float = 60.0,
) -> CombustorResult:
    """Burn fuel in the primary stream and enforce T4 limits.

    The combustor is modelled as an adiabatic, constant-pressure (plus loss)
    heat addition process.  Fuel flow above the T4 limit is not burned; the
    actual fuel flow is reported so the caller can flag a thrust limit.
    """
    if mass_air_kg_s <= 0:
        raise ThermodynamicError("combustor air flow must be positive")
    if commanded_fuel_flow_kg_s < 0:
        raise ThermodynamicError("fuel flow cannot be negative")
    if not 0.0 < combustion_efficiency <= 1.0:
        raise ThermodynamicError("combustion efficiency must be in (0, 1]")
    if not 0.0 <= pressure_loss_fraction < 0.5:
        raise ThermodynamicError("combustor pressure loss out of range")
    if t4_max_k <= t4_min_k:
        raise ThermodynamicError("invalid T4 limits")

    flags: list[str] = []
    commanded_rise = temperature_rise_for_fuel_flow(
        mass_air_kg_s, commanded_fuel_flow_kg_s, combustion_efficiency, fuel_lhv_j_kg
    )
    requested_t4 = temperature_in_k + commanded_rise
    lower_bound = max(t4_min_k, temperature_in_k + minimum_rise_k)

    if requested_t4 > t4_max_k:
        t4 = t4_max_k
        flags.append("T4_LIMIT_MAX")
    elif requested_t4 < lower_bound:
        t4 = lower_bound
        flags.append("T4_LIMIT_MIN")
    else:
        t4 = requested_t4

    actual_fuel = (
        mass_air_kg_s
        * CP_HOT
        * (t4 - temperature_in_k)
        / (combustion_efficiency * fuel_lhv_j_kg)
    )
    actual_fuel = max(actual_fuel, 0.0)
    far = actual_fuel / mass_air_kg_s
    heat_release = actual_fuel * combustion_efficiency * fuel_lhv_j_kg
    p_out = pressure_in_pa * (1.0 - pressure_loss_fraction)

    return CombustorResult(
        station_in=station_in,
        station_out=station_out,
        mass_air_kg_s=mass_air_kg_s,
        fuel_flow_kg_s=actual_fuel,
        commanded_fuel_flow_kg_s=commanded_fuel_flow_kg_s,
        fuel_air_ratio=far,
        temperature_in_k=temperature_in_k,
        temperature_out_k=t4,
        pressure_in_pa=pressure_in_pa,
        pressure_out_pa=p_out,
        pressure_loss_fraction=pressure_loss_fraction,
        combustion_efficiency=combustion_efficiency,
        heat_release_w=heat_release,
        flags=tuple(flags),
    )
