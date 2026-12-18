"""Headless GUI smoke tests: main window, all pages, upload wizard and simulation controller."""
from __future__ import annotations

import time

import pytest

from config.settings import SAMPLE_DATA_DIR
from dashboard.main_window import NAV_KEYS, MainWindow

SAMPLE_CSV = SAMPLE_DATA_DIR / "sample_custom_turbofan.csv"


def _pump(app, seconds: float) -> None:
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


@pytest.fixture()
def app_state(qapp):
    from dashboard.app_state import AppState

    state = AppState()
    state.start()
    yield state
    state.shutdown()


@pytest.fixture()
def window(qapp, app_state):
    from dashboard.theme import apply_theme

    apply_theme(qapp)
    win = MainWindow(app_state, restore_session=False)
    win.show()
    qapp.processEvents()
    yield win
    win.close()
    qapp.processEvents()


def test_main_window_has_all_nav_pages(window, qapp):
    assert len(NAV_KEYS) == 10
    assert window.nav_list.count() == 10
    assert list(window.pages) == NAV_KEYS
    for key in NAV_KEYS:
        window.navigate(key)
        qapp.processEvents()
        assert window.stack.currentWidget() is window.pages[key]
        assert window.current_key() == key
        page = window.pages[key]
        assert page.title_label.text()


def test_navigation_request_signal_switches_page(window, qapp):
    window.navigate("twin")
    qapp.processEvents()
    window.pages["twin"].navigate_requested.emit("diagnosis")
    qapp.processEvents()
    assert window.current_key() == "diagnosis"


def test_twin_controller_controls_and_faults(window, app_state, qapp):
    twin = app_state.twin
    twin.set_controls(n1_target_pct=200.0)
    qapp.processEvents()
    assert twin.last_snapshot.controls.n1_target_pct <= 105.0
    with pytest.raises(TypeError):
        twin.set_controls(bogus_control=1.0)
    twin.set_fault("compressor_efficiency", 0.6)
    qapp.processEvents()
    assert twin.last_snapshot.has_active_fault
    twin.clear_faults()
    qapp.processEvents()
    assert not twin.last_snapshot.has_active_fault
    twin.reset()
    qapp.processEvents()


def test_simulation_controller_state_machine(window, app_state, qapp):
    sim = app_state.sim
    assert sim.state == "stopped"
    sim.start_simulation()
    _pump(qapp, 0.4)
    assert sim.state == "running"
    assert app_state.sim_snapshot_latest is not None
    sim.pause_simulation()
    _pump(qapp, 0.3)
    assert sim.state == "paused"
    sim.resume_simulation()
    _pump(qapp, 0.3)
    assert sim.state == "running"
    sim.stop_simulation()
    _pump(qapp, 0.3)
    assert sim.state == "stopped"
    sim.reset_simulation()
    _pump(qapp, 0.3)
    assert sim.state == "stopped"
    assert sim.engine.log == []


def test_custom_upload_wizard_and_rul_guard(window, app_state, qapp):
    page = window.pages["dataset"]
    assert page.load_file(SAMPLE_CSV)
    page.save_processed_check.setChecked(False)
    dataset = page._build_custom()
    qapp.processEvents()
    assert dataset is not None
    assert dataset.n_rows == 540
    assert dataset.n_engines == 3
    assert app_state.dataset is dataset
    assert not app_state.rul_status()["available"]
    assert app_state.predictions() is None


def test_rul_available_after_nasa_dataset(window, app_state, fd001_test, qapp):
    app_state.set_dataset(fd001_test)
    qapp.processEvents()
    status = app_state.rul_status()
    assert status["available"]
    assert status["subset_id"] == "FD001"
    predictions = app_state.predictions()
    qapp.processEvents()
    assert predictions is not None and len(predictions) == 100


def test_diagnosis_via_app_state(window, app_state, qapp):
    app_state.twin.set_fault("compressor_efficiency", 0.6)
    qapp.processEvents()
    result = app_state.run_diagnosis("twin")
    assert result is not None
    assert not result.is_healthy
    assert app_state.last_diagnosis is result
    assert app_state.last_diagnosis_source == "twin"
