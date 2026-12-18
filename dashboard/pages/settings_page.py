"""Settings page: user preferences, file paths and model / dataset status."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QSpinBox, QVBoxLayout, QWidget

from config.settings import (
    APP_FULL_NAME,
    APP_NAME,
    APP_VERSION,
    CONFIG_DIR,
    DOCS_DIR,
    MODELS_DIR,
    OUTPUT_DIR,
    PROCESSED_DATA_DIR,
    PROJECT_ROOT,
    RAW_DATA_DIR,
    SAMPLE_DATA_DIR,
    USER_SETTINGS_PATH,
    NASA_DIR,
)
from dashboard.theme import PALETTE
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    StatusChip,
    combo_box,
    form_label,
    make_button,
)

DEFAULTS = {
    "author": "AERO-TWIN AI",
    "sim_speed": 1.0,
    "live_window_s": 60.0,
    "include_plots": True,
    "notes": "",
    "show_raw_units": True,
}


class SettingsPage(BasePage):
    def __init__(self, state, parent=None):
        super().__init__(
            "Settings",
            f"{APP_NAME} {APP_VERSION} — {APP_FULL_NAME}. User preferences are stored in config/user_settings.json; paths and model status are shown for this installation.",
            parent,
        )
        self.state = state

        self.saved_chip = StatusChip("SAVED")
        self.add_header_widget(self.saved_chip)

        # ---- preferences -----------------------------------------------------
        self.prefs_card = Card("User preferences", "Changes take effect immediately when saved.")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        self.author_edit = QLineEdit(str(state.settings.get("author", "AERO-TWIN AI")))
        self.author_edit.setMaximumWidth(320)
        self.speed_combo = combo_box(
            [(0.25, "0.25x"), (0.5, "0.5x"), (1.0, "1x"), (2.0, "2x"), (5.0, "5x"), (10.0, "10x")],
            current=float(state.settings.get("sim_speed", 1.0)),
        )
        self.window_spin = QSpinBox()
        self.window_spin.setRange(10, 600)
        self.window_spin.setSingleStep(5)
        self.window_spin.setSuffix(" s")
        self.window_spin.setValue(int(round(float(state.settings.get("live_window_s", 60.0)))))
        self.include_plots_check = QCheckBox("Include matplotlib figures in generated reports by default")
        self.include_plots_check.setChecked(bool(state.settings.get("include_plots", True)))
        self.show_units_check = QCheckBox("Show raw dataset units alongside converted units in labels")
        self.show_units_check.setChecked(bool(state.settings.get("show_raw_units", True)))
        self.notes_edit = QPlainTextEdit(str(state.settings.get("notes", "")))
        self.notes_edit.setPlaceholderText("Default notes included in generated reports (editable on the Reports page).")
        self.notes_edit.setMaximumHeight(90)

        grid.addWidget(form_label("Author / organisation"), 0, 0)
        grid.addWidget(self.author_edit, 0, 1)
        grid.addWidget(form_label("Default simulation playback speed"), 1, 0)
        grid.addWidget(self.speed_combo, 1, 1)
        grid.addWidget(form_label("Live plot rolling window"), 2, 0)
        grid.addWidget(self.window_spin, 2, 1)
        grid.addWidget(self.include_plots_check, 3, 0, 1, 2)
        grid.addWidget(self.show_units_check, 4, 0, 1, 2)
        grid.addWidget(form_label("Default report notes"), 5, 0)
        grid.addWidget(self.notes_edit, 5, 1)
        grid.setColumnStretch(1, 1)
        self.prefs_card.add_layout(grid)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.save_btn = make_button("Save preferences", "primary", slot=self.save_preferences)
        self.defaults_btn = make_button("Restore defaults", "ghost", slot=self.restore_defaults)
        btn_row.addWidget(self.save_btn)
        btn_row.addWidget(self.defaults_btn)
        btn_row.addStretch(1)
        self.prefs_card.add_layout(btn_row)
        self.save_message = QLabel("")
        self.save_message.setWordWrap(True)
        self.save_message.setObjectName("muted")
        self.prefs_card.add(self.save_message)
        self.add(self.prefs_card)

        # ---- system status / paths ------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(12)
        self.paths_card = Card("Folders & configuration files", "All paths are derived from the project root C:\\AERO_TWIN_AI.")
        self.paths_table = DataTable(min_height=290, max_height=380)
        self.paths_card.add(self.paths_table)
        self.paths_card.add_header_widget(make_button("Open project root", "ghost", slot=lambda: self._open_dir(PROJECT_ROOT)))
        self.paths_card.add_header_widget(make_button("Open output folder", "ghost", slot=lambda: self._open_dir(OUTPUT_DIR)))
        row.addWidget(self.paths_card, 1)

        self.status_card = Card("Installation status")
        self.status_table = DataTable(min_height=290, max_height=380)
        self.status_card.add(self.status_table)
        status_btns = QHBoxLayout()
        status_btns.setSpacing(8)
        self.reload_models_btn = make_button("Reload AI models", "secondary", slot=self.reload_models)
        status_btns.addWidget(self.reload_models_btn)
        status_btns.addStretch(1)
        self.status_card.add_layout(status_btns)
        row.addWidget(self.status_card, 1)
        self.add_layout(row)

        # ---- datasets & models lists ----------------------------------------
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.models_card = Card("Registered AI models (NASA C-MAPSS only)", "Only models listed here can produce RUL / anomaly predictions, and only for the matching NASA subset.")
        self.models_table = DataTable(min_height=190, max_height=300)
        self.models_card.add(self.models_table)
        row2.addWidget(self.models_card, 1)

        self.datasets_card = Card("Datasets in data/processed", "Saved processed datasets (canonical CSV + JSON metadata) available for reloading.")
        self.datasets_table = DataTable(min_height=190, max_height=300)
        self.datasets_card.add(self.datasets_table)
        ds_btns = QHBoxLayout()
        ds_btns.setSpacing(8)
        ds_btns.addWidget(make_button("Refresh", "ghost", slot=self.refresh_from_state))
        ds_btns.addStretch(1)
        self.datasets_card.add_layout(ds_btns)
        row2.addWidget(self.datasets_card, 1)
        self.add_layout(row2)

        # ---- about -----------------------------------------------------------
        self.about_card = Card("About & disclaimer")
        self.about_label = QLabel(
            f"{APP_NAME} {APP_VERSION} — {APP_FULL_NAME}.\n\n"
            "The digital twin and simulation use the generic, map-free reference turbofan REF-TF-01. It is a physics-based teaching / "
            "engineering model and does NOT represent any specific real engine or manufacturer data. All twin, simulation and diagnosis "
            "values are SIMULATED / CALCULATED.\n\n"
            "The AI predictive-maintenance models are trained and validated only on the NASA C-MAPSS turbofan degradation archive "
            "(FD001–FD004, published NASA units). They are never applied to the digital twin, simulations or custom uploads. "
            "Custom datasets show NOT AVAILABLE for parameters or predictions that cannot be supported.\n\n"
            "No value in this application is invented: measured values come from the source files, calculated values from the "
            "thermodynamic equations, AI predictions from validated models and simulated values from the twin model."
        )
        self.about_label.setWordWrap(True)
        self.about_label.setObjectName("muted")
        self.about_card.add(self.about_label)
        self.add(self.about_card)

        self.state.settings_changed.connect(self._sync_from_settings)
        self.state.dataset_changed.connect(self.refresh_from_state)
        self.refresh_from_state()

    # ------------------------------------------------------------------ actions
    def _open_dir(self, path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def save_preferences(self) -> None:
        author = self.author_edit.text().strip() or "AERO-TWIN AI"
        self.state.update_settings(
            author=author,
            sim_speed=float(self.speed_combo.currentData()),
            live_window_s=float(self.window_spin.value()),
            include_plots=bool(self.include_plots_check.isChecked()),
            show_raw_units=bool(self.show_units_check.isChecked()),
            notes=self.notes_edit.toPlainText().strip(),
        )
        self.saved_chip.set_status("SAVED")
        self.save_message.setStyleSheet(f"color: {PALETTE['green']}; font-weight: 600;")
        self.save_message.setText(
            f"Preferences saved to {USER_SETTINGS_PATH.name}: author '{author}', playback speed {self.speed_combo.currentData()}x, "
            f"live window {self.window_spin.value()} s, report plots {'on' if self.include_plots_check.isChecked() else 'off'}."
        )
        self.state.notify("Settings saved to config/user_settings.json")

    def restore_defaults(self) -> None:
        self.author_edit.setText(DEFAULTS["author"])
        idx = self.speed_combo.findData(DEFAULTS["sim_speed"])
        self.speed_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.window_spin.setValue(int(DEFAULTS["live_window_s"]))
        self.include_plots_check.setChecked(bool(DEFAULTS["include_plots"]))
        self.show_units_check.setChecked(bool(DEFAULTS["show_raw_units"]))
        self.notes_edit.setPlainText(str(DEFAULTS["notes"]))
        self.saved_chip.set_status("UNSAVED")
        self.save_message.setStyleSheet(f"color: {PALETTE['orange']}; font-weight: 600;")
        self.save_message.setText("Default values restored in the form. Press 'Save preferences' to apply and persist them.")
        self.state.notify("Settings form restored to defaults (not yet saved).")

    def reload_models(self) -> None:
        try:
            self.state.reload_models()
        except Exception as exc:  # noqa: BLE001
            self.state.notify(f"Model reload failed: {exc}")
            return
        self.refresh_from_state()
        self.state.notify(f"AI models reloaded: {self.state.models.status_text()}")

    def _sync_from_settings(self) -> None:
        s = self.state.settings
        self.author_edit.setText(str(s.get("author", DEFAULTS["author"])))
        idx = self.speed_combo.findData(float(s.get("sim_speed", DEFAULTS["sim_speed"])))
        if idx >= 0:
            self.speed_combo.blockSignals(True)
            self.speed_combo.setCurrentIndex(idx)
            self.speed_combo.blockSignals(False)
        self.window_spin.setValue(int(round(float(s.get("live_window_s", DEFAULTS["live_window_s"])))))
        self.include_plots_check.setChecked(bool(s.get("include_plots", DEFAULTS["include_plots"])))
        self.show_units_check.setChecked(bool(s.get("show_raw_units", DEFAULTS["show_raw_units"])))
        self.notes_edit.setPlainText(str(s.get("notes", "")))

    # ------------------------------------------------------------------ display
    def refresh_from_state(self) -> None:
        paths = [
            ("Project root", PROJECT_ROOT),
            ("Configuration", CONFIG_DIR),
            ("NASA C-MAPSS raw data", NASA_DIR),
            ("Raw data root", RAW_DATA_DIR),
            ("Processed datasets", PROCESSED_DATA_DIR),
            ("Bundled sample files", SAMPLE_DATA_DIR),
            ("Trained models", MODELS_DIR),
            ("Reports output", OUTPUT_DIR),
            ("Documentation", DOCS_DIR),
            ("User settings file", USER_SETTINGS_PATH),
        ]
        rows = [{"item": label, "path": str(path), "exists": "yes" if path.exists() else "no"} for label, path in paths]
        self.paths_table.set_data(
            rows,
            columns=[("item", "Location"), ("exists", "Exists"), ("path", "Path")],
            stretch_columns=["path"],
        )

        avail = self.state.nasa_availability()
        status_rows = [
            {"item": "NASA archive status", "value": "  |  ".join(f"{k}: {'available' if v else 'MISSING'}" for k, v in avail.items()), "state": "OK" if all(avail.values()) else "PARTIAL"},
            {"item": "AI model registry", "value": self.state.models.status_text(), "state": "OK" if self.state.models.trained_subsets() else "NONE"},
            {"item": "Active dataset", "value": (f"{self.state.dataset.name} ({self.state.dataset.kind.value})" if self.state.dataset else "none loaded"), "state": "OK" if self.state.dataset else "NONE"},
            {"item": "RUL applicability", "value": self.state.rul_status().get("message", ""), "state": "AVAILABLE" if self.state.rul_status().get("available") else "NOT AVAILABLE"},
            {"item": "Simulation worker", "value": self.state.sim.state.upper(), "state": self.state.sim.state.upper()},
            {"item": "Custom scenarios", "value": f"{len([s for s in self.state.scenarios.all() if not s.builtin])} saved (total {len(self.state.scenarios.all())} incl. built-in)", "state": "OK"},
        ]
        self.status_table.set_data(
            status_rows,
            columns=[("item", "Item"), ("state", "State"), ("value", "Detail")],
            stretch_columns=["value"],
        )

        model_rows = []
        for sid, entry in self.state.models.registry.get("subsets", {}).items():
            mt = entry.get("best_model", "")
            payload = entry.get("models", {}).get(mt, {})
            test = payload.get("test", {})
            model_rows.append(
                {
                    "subset": sid,
                    "selected": str(mt).upper(),
                    "test_rmse": test.get("rmse"),
                    "test_r2": test.get("r2"),
                    "anomaly": "present" if "anomaly" in entry else "missing",
                }
            )
        self.models_table.set_data(
            model_rows,
            columns=[("subset", "Subset"), ("selected", "Selected model"), ("test_rmse", "Test RMSE"), ("test_r2", "Test R²"), ("anomaly", "Anomaly detector")],
            formatters={"test_rmse": lambda v: f"{v:.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE", "test_r2": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE"},
            stretch_columns=["anomaly"],
        )
        if not model_rows:
            self.models_table.set_data([{"subset": "none", "selected": "NOT AVAILABLE", "test_rmse": None, "test_r2": None, "anomaly": "run python -m ml.train"}],
                                       columns=[("subset", "Subset"), ("selected", "Selected model"), ("test_rmse", "Test RMSE"), ("test_r2", "Test R²"), ("anomaly", "Anomaly detector")])

        ds_rows = []
        for name in self.state.processed_datasets():
            csv_path = PROCESSED_DATA_DIR / f"{name}.csv"
            meta_path = PROCESSED_DATA_DIR / f"{name}.meta.json"
            ds_rows.append({"name": name, "csv": "yes" if csv_path.exists() else "no", "meta": "yes" if meta_path.exists() else "no"})
        self.datasets_table.set_data(
            ds_rows,
            columns=[("name", "Processed dataset"), ("csv", "CSV"), ("meta", "Metadata")],
            stretch_columns=["name"],
        )
        if not ds_rows:
            self.datasets_table.set_data([{"name": "none", "csv": "-", "meta": "run a custom upload or the sample generator"}],
                                         columns=[("name", "Processed dataset"), ("csv", "CSV"), ("meta", "Metadata")])

    def on_show(self) -> None:
        self.refresh_from_state()
