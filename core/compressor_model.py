"""Compressor / fan component model (map-free, design-point scaling)."""
from __future__ import annotations

from dataclasses import dataclass

from core.thermodynamics import (
    CP_COLD,
    GAMMA_COLD,
    ThermodynamicError,
    compressor_outlet_temperature,
)


@dataclass(frozen=True)
class CompressorResult:
    station_in: str
    station_out: str
    mass_flow_kg_s: float
    pressure_ratio: float
    temperature_in_k: float
    temperature_out_k: float
    pressure_in_pa: float
    pressure_out_pa: float
    isentropic_efficiency: float
    power_w: float
    corrected_speed_pct: float
    degradation_factor: float = 1.0

    @property
    def temperature_rise_k(self) -> float:
        return self.temperature_out_k - self.temperature_in_k


def pressure_ratio_from_speed(
    design_pressure_ratio: float,
    corrected_speed_pct: float,
    exponent: float = 1.5,
) -> float:
    """Simplified speed-line: PR = 1 + (PR_design - 1) * (N/N_design)^exponent.

    A pure square law over-predicts pressure-ratio collapse at idle; the
    exponent 1.5 is a documented, calibrated simplification for this generic
    reference engine (see docs/MATHEMATICAL_MODEL.md).
    """
    if design_pressure_ratio < 1.0:
        raise ThermodynamicError("design pressure ratio must be >= 1")
    if corrected_speed_pct < 0.0:
        raise ThermodynamicError("corrected speed cannot be negative")
    speed_fraction = corrected_speed_pct / 100.0
    return 1.0 + (design_pressure_ratio - 1.0) * speed_fraction ** exponent


def model_compressor(
    station_in: str,
    station_out: str,
    mass_flow_kg_s: float,
    temperature_in_k: float,
    pressure_in_pa: float,
    pressure_ratio: float,
    isentropic_efficiency: float,
    corrected_speed_pct: float,
    degradation_factor: float = 1.0,
) -> CompressorResult:
    """Compress a stream and return the thermodynamic state change and power."""
    if mass_flow_kg_s <= 0:
        raise ThermodynamicError("compressor mass flow must be positive")
    if pressure_ratio < 1.0:
        raise ThermodynamicError("compressor pressure ratio must be >= 1")
    if not 0.0 < degradation_factor <= 1.0:
        raise ThermodynamicError("compressor degradation factor must be in (0, 1]")

    temperature_out = compressor_outlet_temperature(
        temperature_in_k, pressure_ratio, isentropic_efficiency
    )
    pressure_out = pressure_in_pa * pressure_ratio
    power = mass_flow_kg_s * CP_COLD * (temperature_out - temperature_in_k)
    return CompressorResult(
        station_in=station_in,
        station_out=station_out,
        mass_flow_kg_s=mass_flow_kg_s,
        pressure_ratio=pressure_ratio,
        temperature_in_k=temperature_in_k,
        temperature_out_k=temperature_out,
        pressure_in_pa=pressure_in_pa,
        pressure_out_pa=pressure_out,
        isentropic_efficiency=isentropic_efficiency,
        power_w=power,
        corrected_speed_pct=corrected_speed_pct,
        degradation_factor=degradation_factor,
    )


def corrected_mass_flow(
    design_mass_flow_kg_s: float,
    corrected_speed_pct: float,
    inlet_temperature_k: float,
    inlet_pressure_pa: float,
) -> float:
    """Mass flow from corrected-speed similarity.

    m_dot = m_dot_design * (N/N_design) * delta / sqrt(theta), with
    theta = T/T_ref and delta = P/P_ref.  This is a first-order approximation
    of a fan working line.
    """
    if corrected_speed_pct <= 0:
        return 0.0
    theta = inlet_temperature_k / 288.15
    delta = inlet_pressure_pa / 101325.0
    return design_mass_flow_kg_s * (corrected_speed_pct / 100.0) * delta / (theta ** 0.5)
