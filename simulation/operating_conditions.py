"""Flight / ambient operating conditions (ISA) and presets used by the simulation."""
from __future__ import annotations

from dataclasses import dataclass

from core.thermodynamics import (
    AtmosphereState,
    standard_atmosphere,
    total_pressure,
    total_temperature,
    mach_to_velocity,
)

FEET_TO_M = 0.3048

FLIGHT_PRESETS: dict[str, dict[str, float]] = {
    "Sea-level static": {"altitude_m": 0.0, "mach": 0.0, "isa_deviation_k": 0.0},
    "Take-off (M 0.25)": {"altitude_m": 0.0, "mach": 0.25, "isa_deviation_k": 0.0},
    "Climb (10,000 ft, M 0.45)": {"altitude_m": 3048.0, "mach": 0.45, "isa_deviation_k": 0.0},
    "Cruise (35,000 ft, M 0.80)": {"altitude_m": 10668.0, "mach": 0.80, "isa_deviation_k": 0.0},
    "Cruise hot day (ISA +15 K)": {"altitude_m": 10668.0, "mach": 0.80, "isa_deviation_k": 15.0},
    "Cruise cold day (ISA -15 K)": {"altitude_m": 10668.0, "mach": 0.80, "isa_deviation_k": -15.0},
    "High cruise (41,000 ft, M 0.82)": {"altitude_m": 12496.8, "mach": 0.82, "isa_deviation_k": 0.0},
}


@dataclass(frozen=True)
class FlightConditions:
    altitude_m: float = 0.0
    mach: float = 0.0
    isa_deviation_k: float = 0.0

    def atmosphere(self) -> AtmosphereState:
        return standard_atmosphere(self.altitude_m)

    @property
    def ambient_temperature_k(self) -> float:
        return self.atmosphere().temperature_k + self.isa_deviation_k

    @property
    def ambient_pressure_pa(self) -> float:
        return self.atmosphere().pressure_pa

    @property
    def total_temperature_k(self) -> float:
        return total_temperature(self.ambient_temperature_k, self.mach)

    @property
    def total_pressure_pa(self) -> float:
        return total_pressure(self.ambient_pressure_pa, self.mach)

    @property
    def true_airspeed_m_s(self) -> float:
        return mach_to_velocity(self.mach, self.ambient_temperature_k)

    def summary_rows(self) -> list[dict[str, object]]:
        atm = self.atmosphere()
        return [
            {"parameter": "Altitude", "value": round(self.altitude_m, 1), "unit": "m", "provenance": "SIMULATED"},
            {"parameter": "Mach number", "value": round(self.mach, 3), "unit": "-", "provenance": "SIMULATED"},
            {"parameter": "ISA deviation", "value": round(self.isa_deviation_k, 1), "unit": "K", "provenance": "SIMULATED"},
            {"parameter": "Ambient temperature", "value": round(atm.temperature_k + self.isa_deviation_k, 2), "unit": "K", "provenance": "CALCULATED (ISA)"},
            {"parameter": "Ambient pressure", "value": round(atm.pressure_pa, 1), "unit": "Pa", "provenance": "CALCULATED (ISA)"},
            {"parameter": "True airspeed", "value": round(self.true_airspeed_m_s, 2), "unit": "m/s", "provenance": "CALCULATED"},
            {"parameter": "Total temperature T0", "value": round(self.total_temperature_k, 2), "unit": "K", "provenance": "CALCULATED"},
            {"parameter": "Total pressure P0", "value": round(self.total_pressure_pa, 1), "unit": "Pa", "provenance": "CALCULATED"},
        ]


def feet(value_ft: float) -> float:
    return value_ft * FEET_TO_M


def flight_level(fl: float) -> float:
    """Flight level (hundreds of feet) to metres."""
    return fl * 100.0 * FEET_TO_M


def isa_at_altitude(altitude_m: float) -> dict[str, float]:
    state = standard_atmosphere(altitude_m)
    return {
        "altitude_m": altitude_m,
        "temperature_k": state.temperature_k,
        "pressure_kpa": state.pressure_pa / 1000.0,
        "density_kg_m3": state.density_kg_m3,
        "speed_of_sound_m_s": state.speed_of_sound_m_s,
    }


def preset_controls(name: str) -> dict[str, float]:
    if name not in FLIGHT_PRESETS:
        raise KeyError(f"unknown flight preset '{name}'")
    return dict(FLIGHT_PRESETS[name])
