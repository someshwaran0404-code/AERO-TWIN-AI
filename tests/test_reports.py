"""Report composition and PDF / CSV / Excel export."""
from __future__ import annotations

import pytest

from digital_twin.diagnosis import FaultDiagnoser
from digital_twin.twin_engine import TwinEngine, default_controls
from reports.report_generator import (
    PROVENANCE_LEGEND,
    ReportInputs,
    build_report,
    export_all,
)
from simulation.simulation_engine import SimulationEngine


@pytest.fixture(scope="module")
def report_document():
    twin = TwinEngine(seed=7)
    twin.set_fault("compressor_efficiency", 0.6)
    twin_snapshot = twin.compute(default_controls(twin.engine))
    diagnosis = FaultDiagnoser(twin).diagnose(twin_snapshot)

    sim = SimulationEngine(seed=7)
    sim.begin_run()
    for _ in range(40):
        sim.advance(sim.dt_s)
    sim.stop()
    sim_snapshot = sim.last_snapshot
    simulation_log = sim.log_frame()

    inputs = ReportInputs(
        twin_snapshot=twin_snapshot,
        simulation_snapshot=sim_snapshot,
        simulation_log=simulation_log,
        simulation_state=sim.running,
        diagnosis=diagnosis,
        author="pytest",
        notes="Automated report test.",
        include_plots=False,
    )
    return build_report(inputs, sections=["overview", "twin", "simulation", "diagnosis"])


def test_report_sections_and_tables(report_document):
    doc = report_document
    keys = [section.key for section in doc.sections]
    assert keys == ["overview", "twin", "simulation", "diagnosis"]
    assert doc.n_tables > 0
    assert "SIMULATED" in doc.summary_text()
    assert {tag for tag, _ in doc.legend} >= {tag for tag, _ in PROVENANCE_LEGEND}


def test_export_all_formats(report_document, tmp_path):
    files = export_all(report_document, tmp_path, stem="pytest_report")
    assert set(files) == {"pdf", "csv", "excel"}
    for kind, path in files.items():
        assert path.exists(), kind
        assert path.stat().st_size > 0, kind
    pdf_bytes = files["pdf"].read_bytes()
    assert pdf_bytes.startswith(b"%PDF")
    assert files["excel"].read_bytes().startswith(b"PK")
    csv_text = files["csv"].read_text(encoding="utf-8", errors="replace")
    assert "SIMULATED" in csv_text
    assert "CALCULATED" in csv_text


def test_export_csv_contains_section_names(report_document, tmp_path):
    files = export_all(report_document, tmp_path, stem="pytest_sections")
    text = files["csv"].read_text(encoding="utf-8", errors="replace").lower()
    assert "overview" in text
    assert "digital twin" in text or "twin" in text
