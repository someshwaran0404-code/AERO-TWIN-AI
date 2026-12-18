"""Qt-independent simulation engine and scenario library."""
from __future__ import annotations

import pytest

from simulation.scenario_manager import ScenarioManager
from simulation.operating_conditions import FLIGHT_PRESETS
from simulation.simulation_engine import LOG_COLUMNS, SimulationEngine


@pytest.fixture()
def sim() -> SimulationEngine:
    return SimulationEngine(seed=7)


def test_begin_run_records_samples(sim):
    first = sim.begin_run()
    assert sim.running and sim.session_active
    assert first.time_s == pytest.approx(0.0)
    for _ in range(20):
        sim.advance(sim.dt_s)
    assert sim.sim_time_s == pytest.approx(20 * sim.dt_s, rel=1e-6)
    assert len(sim.log) >= 21
    assert sim.cycle >= 1


def test_preview_does_not_log(sim):
    sim.begin_run()
    rows = len(sim.log)
    snapshot = sim.preview()
    assert snapshot is not None
    assert len(sim.log) == rows


def test_pause_resume_stop(sim):
    sim.begin_run()
    sim.advance(sim.dt_s)
    sim.pause()
    assert not sim.running
    time_before = sim.sim_time_s
    sim.advance(sim.dt_s)
    assert sim.sim_time_s == time_before
    sim.resume()
    sim.advance(sim.dt_s)
    assert sim.sim_time_s > time_before
    sim.stop()
    assert not sim.running and not sim.session_active


def test_reset_clears_log_and_time(sim):
    sim.begin_run()
    for _ in range(5):
        sim.advance(sim.dt_s)
    snapshot = sim.reset()
    assert snapshot is not None
    assert sim.log == []
    assert sim.sim_time_s == 0.0
    assert sim.cycle == 0
    assert not sim.running and not sim.session_active


def test_control_change_moves_n1_toward_target(sim):
    sim.begin_run()
    start = sim.n1_actual
    sim.set_controls(n1_target_pct=95.0)
    for _ in range(120):
        sim.advance(sim.dt_s)
    assert sim.n1_actual > start
    assert sim.n1_actual == pytest.approx(95.0, abs=2.0)


def test_fault_reduces_health_and_clear_restores(sim):
    healthy = sim.preview()
    assert healthy.health_index > 95
    sim.set_fault("compressor_efficiency", 0.6)
    faulted = sim.preview()
    assert faulted.has_active_fault
    assert faulted.health_index < healthy.health_index
    sim.clear_faults()
    restored = sim.preview()
    assert restored.health_index == pytest.approx(healthy.health_index, abs=0.5)


def test_log_frame_has_expected_columns(sim):
    sim.begin_run()
    for _ in range(5):
        sim.advance(sim.dt_s)
    frame = sim.log_frame()
    assert list(frame.columns) == LOG_COLUMNS
    assert len(frame) == len(sim.log)
    assert (frame["thrust_kn"] > 0).all()


def test_scenario_library_builtins():
    manager = ScenarioManager()
    scenarios = manager.all()
    assert len(scenarios) >= 9
    keys = {s.key for s in scenarios}
    assert len(keys) == len(scenarios)
    for scenario in scenarios:
        assert scenario.name
        assert scenario.description
        assert scenario.fault_text()
        assert scenario.to_dict()


def test_flight_presets_are_complete():
    assert FLIGHT_PRESETS
    for name, preset in FLIGHT_PRESETS.items():
        assert name
        assert {"altitude_m", "mach", "isa_deviation_k"} <= set(preset)
        assert preset["altitude_m"] >= 0
        assert 0.0 <= preset["mach"] <= 1.0
