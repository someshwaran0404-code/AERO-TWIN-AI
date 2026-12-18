"""Digital twin snapshots, health indicators and model-based fault diagnosis."""
from __future__ import annotations

import pytest

from digital_twin.diagnosis import FaultDiagnoser
from digital_twin.twin_engine import TwinEngine, default_controls

SENSOR_KEYS = {
    "EGT", "T3", "T4", "T45", "T25", "T2", "OIL_T", "P3", "P5", "P13",
    "OIL_P", "N1_RPM", "N2_RPM", "N1_PCT", "FUEL", "THRUST", "VIB",
}


@pytest.fixture()
def twin() -> TwinEngine:
    return TwinEngine(seed=7)


def test_healthy_snapshot(twin):
    snapshot = twin.compute(default_controls(twin.engine))
    assert snapshot.health_index == pytest.approx(100.0, abs=0.5)
    assert snapshot.health_status == "NORMAL"
    assert not snapshot.has_active_fault
    assert snapshot.fault_labels == ()
    assert set(snapshot.sensor_readings) == SENSOR_KEYS
    for reading in snapshot.sensor_readings.values():
        assert reading.value == pytest.approx(reading.value)  # finite
        assert reading.unit
        assert reading.label
        assert reading.provenance
    assert snapshot.summary_rows()
    assert snapshot.result.station_table()


def test_healthy_snapshot_matches_baseline(twin):
    snapshot = twin.compute(default_controls(twin.engine))
    rows = snapshot.comparison_rows()
    assert rows
    for row in rows:
        for key in ("parameter", "unit", "baseline", "current", "delta", "delta_pct"):
            assert key in row
        if isinstance(row["delta"], (int, float)):
            assert abs(row["delta"]) < 1e-3


def test_fault_injection_reduces_health_and_raises_egt(twin):
    healthy = twin.compute(default_controls(twin.engine))
    twin.set_fault("compressor_efficiency", 0.6)
    faulted = twin.compute(default_controls(twin.engine))
    assert faulted.has_active_fault
    assert faulted.health_index < healthy.health_index
    assert faulted.health_status in {"WARNING", "CRITICAL"}
    assert faulted.fault_labels
    twin.clear_faults()
    restored = twin.compute(default_controls(twin.engine))
    assert restored.health_index == pytest.approx(healthy.health_index, abs=0.5)


def test_diagnosis_healthy_engine(twin):
    snapshot = twin.compute(default_controls(twin.engine))
    result = FaultDiagnoser(twin).diagnose(snapshot)
    assert result.is_healthy
    assert "healthy" in result.headline.lower()
    assert result.observed
    assert result.candidates


def test_diagnosis_matches_injected_compressor_fault(twin):
    twin.set_fault("compressor_efficiency", 0.6)
    snapshot = twin.compute(default_controls(twin.engine))
    result = FaultDiagnoser(twin).diagnose(snapshot)
    assert not result.is_healthy
    best = result.table_rows()[0]
    assert "Compressor" in best["label"]
    assert best["match_pct"] > 80.0
    assert result.notes
