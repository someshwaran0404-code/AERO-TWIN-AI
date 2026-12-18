"""Thermodynamic relations: atmosphere, isentropic relations, combustion and nozzle."""
from __future__ import annotations

import math

import pytest

from core.thermodynamics import (
    ThermodynamicError,
    compressor_outlet_temperature,
    compressor_specific_work,
    cp_from_gamma,
    fuel_air_ratio,
    fuel_flow_for_temperature_rise,
    isentropic_pressure_ratio,
    isentropic_temperature_ratio,
    mach_to_velocity,
    nozzle_expansion,
    standard_atmosphere,
    temperature_rise_for_fuel_flow,
    total_pressure,
    total_temperature,
    turbine_pressure_ratio_from_temperature_ratio,
    turbine_temperature_drop_from_pressure_ratio,
)

LHV = 43.0e6


def test_standard_atmosphere_sea_level():
    state = standard_atmosphere(0.0)
    assert state.temperature_k == pytest.approx(288.15, abs=1e-6)
    assert state.pressure_pa == pytest.approx(101325.0, rel=1e-4)
    assert state.density_kg_m3 > 0
    assert 300 < state.speed_of_sound_m_s < 360


def test_standard_atmosphere_tropopause():
    state = standard_atmosphere(11000.0)
    assert state.temperature_k == pytest.approx(216.65, abs=0.05)
    assert state.pressure_pa == pytest.approx(22632.1, rel=5e-3)


def test_standard_atmosphere_pressure_decreases_with_altitude():
    pressures = [standard_atmosphere(h).pressure_pa for h in (0, 5000, 11000, 15000)]
    assert pressures == sorted(pressures, reverse=True)
    assert standard_atmosphere(15000).density_kg_m3 > 0


def test_isentropic_relations_round_trip():
    for pressure_ratio in (1.2, 2.5, 10.0):
        temperature_ratio = isentropic_temperature_ratio(pressure_ratio, 1.4)
        assert isentropic_pressure_ratio(temperature_ratio, 1.4) == pytest.approx(pressure_ratio, rel=1e-12)


def test_cp_from_gamma_matches_ideal_gas():
    gamma, r = 1.4, 287.05
    cp = cp_from_gamma(gamma, r)
    assert cp == pytest.approx(gamma * r / (gamma - 1), rel=1e-12)


def test_compressor_outlet_temperature_and_work():
    ideal = compressor_outlet_temperature(300.0, 10.0, 1.0)
    real = compressor_outlet_temperature(300.0, 10.0, 0.85)
    worse = compressor_outlet_temperature(300.0, 10.0, 0.70)
    assert real > ideal > 300.0
    assert worse > real
    assert compressor_specific_work(300.0, real) > 0


def test_compressor_rejects_invalid_inputs():
    with pytest.raises(ThermodynamicError):
        compressor_outlet_temperature(0.0, 2.0, 0.9)
    with pytest.raises(ThermodynamicError):
        compressor_outlet_temperature(300.0, 2.0, 0.0)


def test_turbine_temperature_drop_and_pressure_ratio_consistency():
    t_in = 1600.0
    drop = turbine_temperature_drop_from_pressure_ratio(t_in, 3.0, 0.9)
    assert 0 < drop < t_in
    lower_eff = turbine_temperature_drop_from_pressure_ratio(t_in, 3.0, 0.8)
    assert lower_eff < drop
    ratio = turbine_pressure_ratio_from_temperature_ratio((t_in - drop) / t_in, 0.9)
    assert ratio > 1.0


def test_fuel_air_ratio_positive_and_consistent():
    far = fuel_air_ratio(800.0, 1600.0, 0.99, LHV)
    assert 0 < far < 0.1
    m_air = 50.0
    m_fuel = fuel_flow_for_temperature_rise(m_air, 800.0, 1600.0, 0.99, LHV)
    assert m_fuel == pytest.approx(far * m_air, rel=1e-9)
    rise = temperature_rise_for_fuel_flow(m_air, m_fuel, 0.99, LHV)
    assert rise == pytest.approx(800.0, rel=1e-6)


def test_fuel_air_ratio_rejects_reversed_temperatures():
    with pytest.raises(ThermodynamicError):
        fuel_air_ratio(1600.0, 800.0, 0.99, LHV)


def test_mach_and_total_conditions():
    velocity = mach_to_velocity(0.8, 250.0)
    assert velocity == pytest.approx(0.8 * math.sqrt(1.4 * 287.05 * 250.0), rel=1e-6)
    assert total_temperature(250.0, 0.8) > 250.0
    assert total_pressure(50000.0, 0.8) > 50000.0


def test_nozzle_expansion_produces_thrust_terms():
    result = nozzle_expansion(
        total_temperature_k=900.0,
        total_pressure_pa=120000.0,
        ambient_pressure_pa=101325.0,
        mass_flow_kg_s=50.0,
    )
    assert result.exit_velocity_m_s > 0
    assert result.exit_temperature_k < 900.0
    assert result.exit_pressure_pa >= 101325.0 - 1.0
    assert result.exit_area_m2 > 0
    assert result.pressure_thrust_n >= 0


def test_nozzle_rejects_invalid_mass_flow():
    with pytest.raises(ThermodynamicError):
        nozzle_expansion(900.0, 120000.0, 101325.0, 0.0)
