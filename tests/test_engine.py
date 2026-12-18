"""Engine cycle model, degradation model and performance metrics."""
from __future__ import annotations

from dataclasses import replace

import pytest

from config.settings import load_engine_config
from core.degradation_model import DegradationModel, HealthParameters
from core.engine_model import EngineLimitError, OperatingPoint
from core.performance_calculator import PerformanceCalculator


def test_design_point_solves(engine):
    result = engine.design_point()
    assert result.thrust_total_n > 0
    assert result.egt_k > 0
    assert result.egt_limit_k > 0
    assert result.tsfc_g_per_kn_s > 0
    assert 0 < result.eta_thermal <= 1.0
    assert result.m_total_kg_s > 0


def test_station_table_is_complete(engine):
    rows = engine.design_point().station_table()
    assert len(rows) >= 6
    for row in rows:
        assert set(row) >= {"station", "description", "temperature_k", "temperature_c", "pressure_kpa", "provenance"}
        assert row["provenance"]
    temperatures = [r["temperature_k"] for r in rows if isinstance(r["temperature_k"], (int, float))]
    pressures = [r["pressure_kpa"] for r in rows if isinstance(r["pressure_kpa"], (int, float))]
    assert max(temperatures) > min(temperatures)
    assert max(pressures) > min(pressures)


def test_higher_t4_target_needs_more_fuel(engine):
    op = engine.design_operating_point()
    fuel_1500 = engine.fuel_flow_for_t4(1500.0, op)
    fuel_1700 = engine.fuel_flow_for_t4(1700.0, op)
    assert 0 < fuel_1500 < fuel_1700


def test_fuel_limit_raises(engine):
    with pytest.raises(EngineLimitError):
        engine.solve(OperatingPoint(fuel_flow_kg_s=1.0e6))


def test_operating_envelope_is_ordered(engine):
    envelope = engine.operating_envelope()
    assert envelope
    for low, high in envelope.values():
        assert low < high


def test_degradation_model_fault_and_clear():
    model = DegradationModel(load_engine_config())
    healthy = model.health_parameters()
    assert healthy.efficiency_retention == pytest.approx(1.0, abs=1e-6)
    model.set_fault("compressor_efficiency", 0.5)
    degraded = model.health_parameters()
    assert degraded.eta_hpc_mult < 1.0
    assert degraded.efficiency_retention < 1.0
    assert model.active_labels()
    model.clear()
    assert model.health_parameters().efficiency_retention == pytest.approx(1.0, abs=1e-6)
    assert not model.active_labels()


def test_health_index_drops_with_degradation(engine):
    calc = PerformanceCalculator(engine)
    op = engine.design_operating_point()
    healthy_result = engine.solve(op)
    healthy_index = calc.health_index(healthy_result)
    assert healthy_index == pytest.approx(100.0, abs=0.5)

    health = HealthParameters(eta_hpc_mult=0.88, eta_hpt_mult=0.92)
    degraded_result = engine.solve(replace(op, health=health))
    degraded_index = calc.health_index(degraded_result, reference=healthy_result)
    assert 0.0 <= degraded_index < healthy_index


def test_degradation_changes_cycle_outputs(engine):
    op = engine.design_operating_point()
    healthy = engine.solve(op)
    faulted = engine.solve(replace(op, health=HealthParameters(eta_hpc_mult=0.85)))
    assert faulted.thrust_total_n < healthy.thrust_total_n
    assert faulted.egt_k != pytest.approx(healthy.egt_k)
