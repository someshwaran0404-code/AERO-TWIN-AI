"""Turbine model: work extraction, pressure ratio and efficiency."""
from __future__ import annotations

from dataclasses import dataclass

from core.thermodynamics import (
    CP_HOT,
    ThermodynamicError,
    turbine_pressure_ratio_from_temperature_ratio,
)


@dataclass(frozen=True)
class TurbineResult:
    station_in: str
    station_out: str
    mass_flow_kg_s: float
    temperature_in_k: float
    temperature_out_k: float
    pressure_in_pa: float
    pressure_out_pa: float
    pressure_ratio: float
    isentropic_efficiency: float
    mechanical_efficiency: float
    gas_power_extracted_w: float
    shaft_power_delivered_w: float
    degradation_factor: float = 1.0

    @property
    def temperature_drop_k(self) -> float:
        return self.temperature_in_k - self.temperature_out_k


def model_turbine(
    station_in: str,
    station_out: str,
    mass_flow_kg_s: float,
    temperature_in_k: float,
    pressure_in_pa: float,
    required_shaft_power_w: float,
    isentropic_efficiency: float,
    mechanical_efficiency: float,
    degradation_factor: float = 1.0,
    minimum_exit_temperature_k: float = 250.0,
) -> TurbineResult:
    """Extract the shaft power required by the matching compressor."""
    if mass_flow_kg_s <= 0:
        raise ThermodynamicError("turbine mass flow must be positive")
    if required_shaft_power_w < 0:
        raise ThermodynamicError("required turbine power cannot be negative")
    if not 0.0 < isentropic_efficiency <= 1.0:
        raise ThermodynamicError("turbine efficiency must be in (0, 1]")
    if not 0.0 < mechanical_efficiency <= 1.0:
        raise ThermodynamicError("mechanical efficiency must be in (0, 1]")
    if not 0.0 < degradation_factor <= 1.0:
        raise ThermodynamicError("turbine degradation factor must be in (0, 1]")

    gas_power = required_shaft_power_w / mechanical_efficiency
    temperature_drop = gas_power / (mass_flow_kg_s * CP_HOT)
    temperature_out = temperature_in_k - temperature_drop
    if temperature_out <= minimum_exit_temperature_k:
        raise ThermodynamicError(
            "turbine work balance requires an exit temperature below the "
            f"physical minimum ({temperature_out:.1f} K)"
        )
    temperature_ratio = temperature_out / temperature_in_k
    pressure_ratio = turbine_pressure_ratio_from_temperature_ratio(
        temperature_ratio, isentropic_efficiency
    )
    pressure_out = pressure_in_pa / pressure_ratio
    if pressure_out <= 0:
        raise ThermodynamicError("turbine pressure ratio produced non-physical pressure")

    return TurbineResult(
        station_in=station_in,
        station_out=station_out,
        mass_flow_kg_s=mass_flow_kg_s,
        temperature_in_k=temperature_in_k,
        temperature_out_k=temperature_out,
        pressure_in_pa=pressure_in_pa,
        pressure_out_pa=pressure_out,
        pressure_ratio=pressure_ratio,
        isentropic_efficiency=isentropic_efficiency,
        mechanical_efficiency=mechanical_efficiency,
        gas_power_extracted_w=gas_power,
        shaft_power_delivered_w=required_shaft_power_w,
        degradation_factor=degradation_factor,
    )
