"""Exhaust nozzle model: core nozzle (station 9) and bypass nozzle (station 19)."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.thermodynamics import (
    CP_COLD,
    CP_HOT,
    GAMMA_COLD,
    GAMMA_HOT,
    ThermodynamicError,
    nozzle_expansion,
)


@dataclass(frozen=True)
class ExhaustStream:
    station: str
    label: str
    mass_flow_exit_kg_s: float
    ram_mass_flow_kg_s: float
    exit_temperature_k: float
    exit_pressure_pa: float
    exit_velocity_m_s: float
    exit_area_m2: float
    choked: bool
    momentum_thrust_n: float
    pressure_thrust_n: float
    ram_drag_n: float
    net_thrust_n: float
    specific_thrust_n_s_kg: float
    flags: tuple[str, ...] = field(default_factory=tuple)


def model_core_nozzle(
    t5_k: float,
    p5_pa: float,
    ambient_pressure_pa: float,
    mass_air_kg_s: float,
    fuel_flow_kg_s: float,
    flight_velocity_m_s: float,
    velocity_coefficient: float = 0.97,
    total_pressure_loss_fraction: float = 0.01,
) -> ExhaustStream:
    m_gas = mass_air_kg_s + fuel_flow_kg_s
    nozzle = nozzle_expansion(
        total_temperature_k=t5_k,
        total_pressure_pa=p5_pa,
        ambient_pressure_pa=ambient_pressure_pa,
        mass_flow_kg_s=m_gas,
        cp=CP_HOT,
        gamma=GAMMA_HOT,
        velocity_coefficient=velocity_coefficient,
        total_pressure_loss_fraction=total_pressure_loss_fraction,
    )
    momentum = m_gas * nozzle.exit_velocity_m_s
    ram = mass_air_kg_s * flight_velocity_m_s
    net = momentum + nozzle.pressure_thrust_n - ram
    flags = ("CORE_NOZZLE_CHOKED",) if nozzle.choked else ()
    return ExhaustStream(
        station="9",
        label="Core nozzle",
        mass_flow_exit_kg_s=m_gas,
        ram_mass_flow_kg_s=mass_air_kg_s,
        exit_temperature_k=nozzle.exit_temperature_k,
        exit_pressure_pa=nozzle.exit_pressure_pa,
        exit_velocity_m_s=nozzle.exit_velocity_m_s,
        exit_area_m2=nozzle.exit_area_m2,
        choked=nozzle.choked,
        momentum_thrust_n=momentum,
        pressure_thrust_n=nozzle.pressure_thrust_n,
        ram_drag_n=ram,
        net_thrust_n=net,
        specific_thrust_n_s_kg=net / m_gas,
        flags=flags,
    )


def model_bypass_nozzle(
    t13_k: float,
    p13_pa: float,
    ambient_pressure_pa: float,
    mass_flow_kg_s: float,
    flight_velocity_m_s: float,
    velocity_coefficient: float = 0.97,
    total_pressure_loss_fraction: float = 0.01,
) -> ExhaustStream:
    if mass_flow_kg_s <= 0:
        raise ThermodynamicError("bypass mass flow must be positive")
    p_total = p13_pa * (1.0 - total_pressure_loss_fraction)
    if p_total <= ambient_pressure_pa * 1.0005:
        # Fan pressure rise is insufficient for a bypass jet.
        return ExhaustStream(
            station="19",
            label="Bypass nozzle",
            mass_flow_exit_kg_s=mass_flow_kg_s,
            ram_mass_flow_kg_s=mass_flow_kg_s,
            exit_temperature_k=t13_k,
            exit_pressure_pa=ambient_pressure_pa,
            exit_velocity_m_s=flight_velocity_m_s,
            exit_area_m2=0.0,
            choked=False,
            momentum_thrust_n=mass_flow_kg_s * flight_velocity_m_s,
            pressure_thrust_n=0.0,
            ram_drag_n=mass_flow_kg_s * flight_velocity_m_s,
            net_thrust_n=0.0,
            specific_thrust_n_s_kg=0.0,
            flags=("BYPASS_NO_PRESSURE_RATIO",),
        )
    nozzle = nozzle_expansion(
        total_temperature_k=t13_k,
        total_pressure_pa=p13_pa,
        ambient_pressure_pa=ambient_pressure_pa,
        mass_flow_kg_s=mass_flow_kg_s,
        cp=CP_COLD,
        gamma=GAMMA_COLD,
        velocity_coefficient=velocity_coefficient,
        total_pressure_loss_fraction=total_pressure_loss_fraction,
    )
    momentum = mass_flow_kg_s * nozzle.exit_velocity_m_s
    ram = mass_flow_kg_s * flight_velocity_m_s
    net = momentum + nozzle.pressure_thrust_n - ram
    flags = ("BYPASS_NOZZLE_CHOKED",) if nozzle.choked else ()
    return ExhaustStream(
        station="19",
        label="Bypass nozzle",
        mass_flow_exit_kg_s=mass_flow_kg_s,
        ram_mass_flow_kg_s=mass_flow_kg_s,
        exit_temperature_k=nozzle.exit_temperature_k,
        exit_pressure_pa=nozzle.exit_pressure_pa,
        exit_velocity_m_s=nozzle.exit_velocity_m_s,
        exit_area_m2=nozzle.exit_area_m2,
        choked=nozzle.choked,
        momentum_thrust_n=momentum,
        pressure_thrust_n=nozzle.pressure_thrust_n,
        ram_drag_n=ram,
        net_thrust_n=net,
        specific_thrust_n_s_kg=net / mass_flow_kg_s,
        flags=flags,
    )
