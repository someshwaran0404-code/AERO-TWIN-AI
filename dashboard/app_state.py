"""Shared application state for the AERO-TWIN AI dashboard.

``AppState`` owns the long-lived objects (dataset store, model manager, twin
controller, simulation worker, scenario library, user settings) and relays
their Qt signals so that pages never talk to each other directly.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from PySide6.QtCore import QObject, Signal

from config.settings import (
    NASA_SUBSETS,
    DatasetKind,
    nasa_dataset_available,
    persist_user_settings,
    user_settings,
)
from data_engine.dataset_loader import (
    DatasetStore,
    LoadedDataset,
    list_processed_datasets,
    load_nasa_dataset,
    load_processed,
    synthetic_sample_dataset,
)
from digital_twin.diagnosis import DiagnosisResult, FaultDiagnoser, observed_rows
from digital_twin.twin_controller import TwinController
from ml.model_manager import ModelManager, load_training_metrics
from ml.predict import predict_fleet
from reports.report_generator import ReportInputs, simulation_summary_rows
from simulation.scenario_manager import ScenarioManager
from simulation.simulation_controller import SimulationController
from simulation.simulation_engine import SimulationEngine


class AppState(QObject):
    """Central hub shared by all pages of the dashboard."""

    dataset_changed = Signal()
    status_message = Signal(str)
    predictions_changed = Signal()
    settings_changed = Signal()
    sim_snapshot = Signal(object)     # relayed from the worker thread (queued)
    sim_state = Signal(str)           # relayed: running / paused / stopped / reset
    sim_log = Signal()                # relayed (throttled) log updates
    sim_error = Signal(str)
    diagnosis_ready = Signal(object)  # DiagnosisResult

    def __init__(self, parent=None):
        super().__init__(parent)
        self.store = DatasetStore()
        self.models = ModelManager()
        self.twin = TwinController(parent=self)
        self.sim = SimulationController(SimulationEngine(), parent=self)
        self.scenarios = ScenarioManager()
        self.settings: dict[str, Any] = user_settings()
        self.settings.setdefault("author", "AERO-TWIN AI")
        self.settings.setdefault("sim_speed", 1.0)
        self.settings.setdefault("live_window_s", 60.0)
        self.settings.setdefault("include_plots", True)
        self.settings.setdefault("notes", "")

        self.sim_snapshot_latest = None
        self.ml_payload: dict[str, Any] = load_training_metrics()
        self.last_diagnosis: DiagnosisResult | None = None
        self.last_diagnosis_source: str = ""

        self._fleet_cache: dict[tuple[Any, ...], pd.DataFrame] = {}
        self._started = False

        # Relay worker signals through AppState (auto connections become queued
        # because AppState lives in the GUI thread).
        self.sim.snapshot_ready.connect(self._on_sim_snapshot)
        self.sim.state_changed.connect(self._on_sim_state)
        self.sim.log_updated.connect(self.sim_log)
        self.sim.error_occurred.connect(self._on_sim_error)
        self.twin.error_occurred.connect(lambda msg: self.status_message.emit(f"Twin: {msg}"))

    # ------------------------------------------------------------------ life cycle
    def start(self) -> None:
        """Start the background simulation worker thread."""
        if not self._started:
            self._started = True
            self.sim.set_speed(float(self.settings.get("sim_speed", 1.0)))
            self.sim.start()

    def shutdown(self) -> None:
        self.persist_settings()
        try:
            self.sim.shutdown()
        except Exception:  # noqa: BLE001
            pass

    def persist_settings(self) -> None:
        persist_user_settings(self.settings)

    def update_settings(self, **changes: Any) -> None:
        self.settings.update(changes)
        if "sim_speed" in changes:
            self.sim.set_speed(float(changes["sim_speed"]))
        self.persist_settings()
        self.settings_changed.emit()

    # ------------------------------------------------------------ worker relays
    def _on_sim_snapshot(self, snapshot) -> None:
        self.sim_snapshot_latest = snapshot
        self.sim_snapshot.emit(snapshot)

    def _on_sim_state(self, state: str) -> None:
        self.sim_state.emit(state)

    def _on_sim_error(self, message: str) -> None:
        self.sim_error.emit(message)
        self.status_message.emit(f"Simulation stopped: {message}")

    def notify(self, message: str) -> None:
        self.status_message.emit(message)

    def _emit_status(self, message: str) -> None:
        self.status_message.emit(message)

    # ------------------------------------------------------------------ datasets
    @property
    def dataset(self) -> LoadedDataset | None:
        return self.store.current

    def load_nasa(self, subset_id: str, split: str = "test") -> LoadedDataset | None:
        try:
            dataset = load_nasa_dataset(subset_id, split)
        except Exception as exc:  # noqa: BLE001
            self._emit_status(f"Could not load NASA {subset_id} {split}: {exc}")
            return None
        self.set_dataset(dataset, message=f"Loaded NASA C-MAPSS {subset_id} {split} ({dataset.n_engines} engines, {dataset.n_rows:,} rows)")
        return dataset

    def load_processed_dataset(self, name_or_path: str | Path) -> LoadedDataset | None:
        try:
            dataset = load_processed(name_or_path)
        except Exception as exc:  # noqa: BLE001
            self._emit_status(f"Could not load processed dataset: {exc}")
            return None
        self.set_dataset(dataset, message=f"Loaded processed dataset '{dataset.name}' ({dataset.n_rows:,} rows)")
        return dataset

    def load_sample_dataset(self) -> LoadedDataset | None:
        dataset = synthetic_sample_dataset()
        if dataset is None:
            self._emit_status("Synthetic sample dataset is not available (data/processed/sample_custom_turbofan.meta.json missing).")
            return None
        self.set_dataset(dataset, message=f"Loaded synthetic demo upload '{dataset.name}' (SYNTHETIC, not real aircraft data)")
        return dataset

    def load_last_dataset(self) -> None:
        """Restore the dataset selected in the previous session, else FD001 test."""
        last = self.settings.get("last_dataset")
        if isinstance(last, dict):
            try:
                if last.get("type") == "nasa" and nasa_dataset_available(last.get("subset_id", "FD001")):
                    if self.load_nasa(last["subset_id"], last.get("split", "test")) is not None:
                        return
                elif last.get("type") == "processed":
                    if self.load_processed_dataset(last["name"]) is not None:
                        return
            except Exception:  # noqa: BLE001
                pass
        if nasa_dataset_available("FD001"):
            self.load_nasa("FD001", "test")

    def set_dataset(self, dataset: LoadedDataset | None, message: str = "") -> None:
        self.store.set_current(dataset)
        self._fleet_cache.clear()
        self.last_diagnosis = None
        self.last_diagnosis_source = ""
        if dataset is None:
            self.settings["last_dataset"] = None
        elif dataset.is_nasa and dataset.subset_id:
            self.settings["last_dataset"] = {
                "type": "nasa", "subset_id": dataset.subset_id, "split": dataset.meta.get("split", "test"),
            }
        else:
            self.settings["last_dataset"] = {"type": "processed", "name": dataset.name}
        self.persist_settings()
        self.dataset_changed.emit()
        if message:
            self._emit_status(message)

    # ------------------------------------------------------------------ AI models
    def reload_models(self) -> None:
        self.models.reload()
        self.ml_payload = load_training_metrics()
        self._fleet_cache.clear()
        self.predictions_changed.emit()

    def rul_status(self) -> dict[str, Any]:
        return self.models.rul_model_status(self.dataset)

    def anomaly_status(self) -> dict[str, Any]:
        return self.models.anomaly_status(self.dataset)

    def predictions(self, model_type: str | None = None, force: bool = False) -> pd.DataFrame | None:
        """Cached fleet predictions for the active NASA dataset (None if unavailable)."""
        dataset = self.dataset
        status = self.models.rul_model_status(dataset)
        if dataset is None or not status["available"]:
            return None
        model_type = model_type or status.get("model")
        key = (dataset.subset_id, dataset.meta.get("split", ""), dataset.name, model_type, dataset.n_rows)
        if force or key not in self._fleet_cache:
            try:
                frame = predict_fleet(dataset, self.models, model_type=model_type)
            except Exception as exc:  # noqa: BLE001
                self._emit_status(f"Prediction failed: {exc}")
                return None
            self._fleet_cache[key] = frame
            self.predictions_changed.emit()
        return self._fleet_cache[key]

    # --------------------------------------------------------------- simulation
    def sim_controls(self, flight_preset: str | None = None, **changes: Any) -> None:
        self.sim.set_controls(flight_preset=flight_preset, **changes)

    def sim_fault(self, fault: str, severity: float) -> None:
        if fault == "healthy" or severity <= 0:
            self.sim.clear_faults()
        else:
            self.sim.set_fault(fault, float(severity))

    def sim_log_frame(self) -> pd.DataFrame:
        """Thread-safe copy of the recorded simulation log."""
        with self.sim._lock:  # noqa: SLF001 - documented lock on the controller
            return self.sim.engine.log_frame()

    def sim_summary_rows(self) -> list[dict[str, Any]]:
        return simulation_summary_rows(self.sim_log_frame())

    def apply_scenario(self, scenario) -> None:
        self.sim.set_controls(
            flight_preset=scenario.preset,
            n1_target_pct=scenario.n1_target_pct,
            t4_target_k=scenario.t4_target_k,
            auto_fuel=True,
            compressor_efficiency_mult=1.0,
            turbine_efficiency_mult=1.0,
        )
        self.sim.set_faults(dict(scenario.faults))
        self._emit_status(f"Applied scenario '{scenario.name}' (SIMULATED)")

    # ---------------------------------------------------------------- diagnosis
    def diagnosis_source_snapshot(self, source: str):
        if source == "simulation":
            return self.sim_snapshot_latest or getattr(self.sim.engine, "last_snapshot", None)
        return self.twin.last_snapshot

    def run_diagnosis(self, source: str = "twin") -> DiagnosisResult | None:
        snapshot = self.diagnosis_source_snapshot(source)
        if snapshot is None:
            self._emit_status("No snapshot available for diagnosis.")
            return None
        diagnoser = FaultDiagnoser(self.twin.twin) if source == "twin" else FaultDiagnoser(self.sim.engine.twin)
        try:
            result = diagnoser.diagnose(snapshot)
        except Exception as exc:  # noqa: BLE001
            self._emit_status(f"Diagnosis failed: {exc}")
            return None
        self.last_diagnosis = result
        self.last_diagnosis_source = source
        self.diagnosis_ready.emit(result)
        return result

    # ------------------------------------------------------------------ reports
    def build_report_inputs(self, author: str | None = None, notes: str | None = None, include_plots: bool = True) -> ReportInputs:
        dataset = self.dataset
        status = self.rul_status()
        fleet = self.predictions() if (dataset is not None and status.get("available")) else None
        sim_snapshot = self.sim_snapshot_latest or getattr(self.sim.engine, "last_snapshot", None)
        log = self.sim_log_frame()
        diagnosis = self.last_diagnosis
        return ReportInputs(
            dataset=dataset,
            twin_snapshot=self.twin.last_snapshot,
            simulation_snapshot=sim_snapshot,
            simulation_log=log,
            simulation_state=self.sim.state,
            diagnosis=diagnosis,
            diagnosis_observed=observed_rows(diagnosis.observed) if diagnosis is not None else None,
            ml_payload=self.ml_payload,
            fleet_predictions=fleet,
            rul_status=status,
            simulation_summary=simulation_summary_rows(log),
            author=author or self.settings.get("author", "AERO-TWIN AI"),
            notes=(self.settings.get("notes", "") if notes is None else notes),
            include_plots=include_plots,
        )

    # ----------------------------------------------------------------- helpers
    def processed_datasets(self) -> list[str]:
        return list_processed_datasets()

    def nasa_availability(self) -> dict[str, bool]:
        return {subset: nasa_dataset_available(subset) for subset in NASA_SUBSETS}
