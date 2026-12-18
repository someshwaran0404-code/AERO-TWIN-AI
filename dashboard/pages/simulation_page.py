"""Engine Simulation page: real-time worker-driven simulation with scenarios and live plots."""
from __future__ import annotations

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from config.settings import OUTPUT_DIR
from dashboard.theme import PALETTE
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    LabeledSlider,
    MetricChip,
    StatusChip,
    combo_box,
    fit_combo,
    form_label,
    make_button,
)
from dashboard.widgets.plot_helpers import LivePlot
from digital_twin.engine_visualization import EngineSchematicWidget
from reports.csv_export import export_dataframe_csv
from simulation.operating_conditions import FLIGHT_PRESETS
from simulation.simulation_controller import STATE_PAUSED, STATE_RUNNING, STATE_STOPPED
from simulation.fault_injection import Scenario

SPEED_OPTIONS = [(0.25, "0.25x"), (0.5, "0.5x"), (1.0, "1x"), (2.0, "2x"), (5.0, "5x"), (10.0, "10x")]


class SimulationPage(BasePage):
    def __init__(self, state, parent=None):
        super().__init__(
            "Engine Simulation",
            "Real-time REF-TF-01 simulation driven by a background worker thread: spool dynamics, injectable faults, scenarios and live time-history plots (all SIMULATED).",
            parent,
        )
        self.state = state
        self._scenarios = state.scenarios.all()
        self._sim_state = state.sim.state
        self._last_log_rows = 0

        self.state_chip = StatusChip("STOPPED")
        self.add_header_widget(self.state_chip)

        # ---- row 1: controls + scenarios ------------------------------------
        row1 = QHBoxLayout()
        row1.setSpacing(12)

        self.control_card = Card("Simulation control", "START / PAUSE / STOP / RESET are wired to the background worker thread.")
        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.start_btn = make_button("START", "primary", slot=self._start_clicked, tooltip="Begin a fresh run (or resume when paused)")
        self.pause_btn = make_button("PAUSE", "warn", slot=self._pause_clicked, tooltip="Freeze simulation time (keeps the session)")
        self.stop_btn = make_button("STOP", "danger", slot=self._stop_clicked, tooltip="End the run and keep the recorded log")
        self.reset_btn = make_button("RESET", "ghost", slot=self._reset_clicked, tooltip="Clear controls, faults, time and the log")
        for b in (self.start_btn, self.pause_btn, self.stop_btn, self.reset_btn):
            btn_row.addWidget(b)
        btn_row.addStretch(1)
        self.control_card.add_layout(btn_row)

        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.time_chip = MetricChip("Simulated time [s]", "0.0")
        self.cycle_chip = MetricChip("Cycle", "0")
        self.n1_chip = MetricChip("N1 actual [%]", "0.00")
        self.rows_chip = MetricChip("Log samples", "0")
        for chip in (self.time_chip, self.cycle_chip, self.n1_chip, self.rows_chip):
            chips.addWidget(chip, 1)
        self.control_card.add_layout(chips)

        speed_row = QHBoxLayout()
        speed_row.setSpacing(8)
        self.speed_combo = fit_combo(combo_box([(label, value) for value, label in SPEED_OPTIONS], current=float(state.settings.get("sim_speed", 1.0))), 5)
        self.speed_combo.currentIndexChanged.connect(self._speed_changed)
        speed_row.addWidget(form_label("Playback speed"))
        speed_row.addWidget(self.speed_combo)
        speed_row.addStretch(1)
        self.control_card.add_layout(speed_row)

        ctrl_grid = QGridLayout()
        ctrl_grid.setHorizontalSpacing(16)
        ctrl_grid.setVerticalSpacing(6)
        self.n1_slider = LabeledSlider("N1 corrected speed target", 25.0, 105.0, 88.0, decimals=1, unit="%", step=0.5)
        self.preset_combo = fit_combo(combo_box(list(FLIGHT_PRESETS.keys()), current="Cruise (35,000 ft, M 0.80)"), 16)
        apply_preset_btn = make_button("Apply flight condition", "secondary", slot=self._apply_preset)
        ctrl_grid.addWidget(self.n1_slider, 0, 0, 1, 2)
        ctrl_grid.addWidget(form_label("Flight condition"), 1, 0)
        preset_row = QHBoxLayout()
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(apply_preset_btn)
        ctrl_grid.addLayout(preset_row, 1, 1)
        self.control_card.add_layout(ctrl_grid)

        fault_row = QHBoxLayout()
        fault_row.setSpacing(10)
        self._fault_rows = state.twin.fault_library_rows()
        self.fault_combo = fit_combo(combo_box([(r["label"], r["key"]) for r in self._fault_rows], current="compressor_efficiency"), 18)
        self.fault_severity = LabeledSlider("Fault severity", 0.0, 100.0, 60.0, decimals=0, unit="%", step=1.0)
        self.inject_btn = make_button("Inject fault", "warn", slot=self._inject_fault)
        self.clear_faults_btn = make_button("Clear faults", "ghost", slot=self._clear_faults)
        fault_col = QVBoxLayout()
        fault_col.setSpacing(4)
        fault_col.addWidget(form_label("Fault to inject (SIMULATED)"))
        fault_col.addWidget(self.fault_combo)
        fault_row.addLayout(fault_col, 1)
        fault_row.addWidget(self.fault_severity, 1)
        fault_btns = QVBoxLayout()
        fault_btns.setSpacing(4)
        fault_btns.addWidget(self.inject_btn)
        fault_btns.addWidget(self.clear_faults_btn)
        fault_row.addLayout(fault_btns)
        self.control_card.add_layout(fault_row)
        row1.addWidget(self.control_card, 3)

        self.scenario_card = Card("Scenario library", "Built-in scenarios and user-saved scenarios. Applying a scenario updates controls and faults; every scenario is SIMULATED.")
        self.scenario_combo = fit_combo(combo_box([], current=None), 20)
        self.scenario_combo.currentIndexChanged.connect(self._scenario_changed)
        self.scenario_card.add(self.scenario_combo)
        self.scenario_name = QLabel("")
        self.scenario_name.setStyleSheet("font-weight: 700;")
        self.scenario_card.add(self.scenario_name)
        self.scenario_desc = QLabel("")
        self.scenario_desc.setWordWrap(True)
        self.scenario_desc.setObjectName("muted")
        self.scenario_card.add(self.scenario_desc)
        self.scenario_faults = QLabel("")
        self.scenario_faults.setWordWrap(True)
        self.scenario_card.add(self.scenario_faults)
        scen_btns = QHBoxLayout()
        scen_btns.setSpacing(8)
        self.apply_scenario_btn = make_button("Apply scenario", "primary", slot=self._apply_scenario)
        self.delete_scenario_btn = make_button("Delete custom", "ghost", slot=self._delete_scenario)
        scen_btns.addWidget(self.apply_scenario_btn)
        scen_btns.addWidget(self.delete_scenario_btn)
        scen_btns.addStretch(1)
        self.scenario_card.add_layout(scen_btns)
        save_row = QHBoxLayout()
        save_row.setSpacing(8)
        self.save_name_edit = QLineEdit("")
        self.save_name_edit.setPlaceholderText("New scenario name (saves current controls + faults)")
        self.save_scenario_btn = make_button("Save current as scenario", "secondary", slot=self._save_scenario)
        save_row.addWidget(self.save_name_edit, 1)
        save_row.addWidget(self.save_scenario_btn)
        self.scenario_card.add_layout(save_row)
        self.save_message = QLabel("")
        self.save_message.setWordWrap(True)
        self.save_message.setObjectName("muted")
        self.scenario_card.add(self.save_message)
        self.scenario_card.body.addStretch(1)
        row1.addWidget(self.scenario_card, 2)
        self.add_layout(row1)

        # ---- row 2: schematic + live plots ----------------------------------
        row2 = QHBoxLayout()
        row2.setSpacing(12)
        self.schematic_card = Card("Live engine schematic")
        self.schematic_card.set_subtitle("SIMULATED — updates from worker snapshots")
        self.schematic = EngineSchematicWidget(animate=True)
        self.schematic.setMinimumHeight(380)
        self.schematic_card.add(self.schematic, 1)
        row2.addWidget(self.schematic_card, 1)

        plots = QGridLayout()
        plots.setHorizontalSpacing(10)
        plots.setVerticalSpacing(10)
        self.plot_thrust = LivePlot("Net thrust [kN]", ylabel="kN", height=185, window_s=60.0)
        self.plot_thrust.add_series("thrust", "Net thrust", PALETTE["blue"], width=2.2)
        self.plot_egt = LivePlot("Exhaust gas temperature [K]", ylabel="K", height=185, window_s=60.0)
        self.plot_egt.add_series("egt", "EGT", PALETTE["orange"], width=2.2)
        self.plot_egt.add_threshold(1320.0, PALETTE["red"], "limit 1320 K")
        self.plot_health = LivePlot("Health index [%]", ylabel="%", height=185, window_s=60.0)
        self.plot_health.add_series("health", "Health index", PALETTE["accent"], width=2.4, fill=0.0)
        self.plot_health.add_threshold(92.0, PALETTE["orange"], "WARNING 92")
        self.plot_health.add_threshold(70.0, PALETTE["red"], "CRITICAL 70")
        self.plot_health.set_y_range(40.0, 102.0)
        self.plot_tsfc = LivePlot("TSFC [g/(kN·s)]", ylabel="g/(kN·s)", height=185, window_s=60.0)
        self.plot_tsfc.add_series("tsfc", "TSFC", PALETTE["purple"], width=2.2)
        for plot in (self.plot_thrust, self.plot_egt, self.plot_health, self.plot_tsfc):
            plot.setMinimumWidth(220)
        plots.addWidget(self.plot_thrust, 0, 0)
        plots.addWidget(self.plot_egt, 0, 1)
        plots.addWidget(self.plot_health, 1, 0)
        plots.addWidget(self.plot_tsfc, 1, 1)
        row2.addLayout(plots, 1)
        self.add_layout(row2)

        # ---- row 3: log summary ---------------------------------------------
        self.log_card = Card("Recorded simulation history", "Statistics of the time-history log written by the simulation worker (SIMULATED / CALCULATED).")
        self.export_log_btn = self.log_card.add_header_button("Export log CSV", "secondary", slot=self._export_log)
        self.log_table = DataTable(min_height=200, max_height=360)
        self.log_card.add(self.log_table)
        self.log_note = QLabel("No samples recorded yet. Press START to begin a run.")
        self.log_note.setObjectName("muted")
        self.log_note.setWordWrap(True)
        self.log_card.add(self.log_note)
        self.add(self.log_card)

        # ---- populate scenarios & signals -----------------------------------
        self._populate_scenarios(select_key="healthy")
        self.n1_slider.valueChanged.connect(self._n1_changed)
        self.state.sim_state.connect(self._on_state)
        self.state.sim_snapshot.connect(self._on_snapshot)
        self.state.sim_log.connect(self._on_log)
        self.state.settings_changed.connect(self._sync_speed_from_settings)

        self._on_state(self.state.sim.state)
        self._on_snapshot(self.state.sim_snapshot_latest or getattr(self.state.sim.engine, "last_snapshot", None))
        self._on_log()
        self._sync_controls_from_engine()

    # ------------------------------------------------------------------ scenarios
    def _populate_scenarios(self, select_key: str | None = None) -> None:
        self._scenarios = self.state.scenarios.all()
        current = select_key or self.scenario_combo.currentData()
        self.scenario_combo.blockSignals(True)
        self.scenario_combo.clear()
        for scenario in self._scenarios:
            label = f"{scenario.name}  [{'built-in' if scenario.builtin else 'custom'}]"
            self.scenario_combo.addItem(label, scenario.key)
        idx = self.scenario_combo.findData(current) if current else -1
        if idx < 0 and self.scenario_combo.count():
            idx = 0
        if idx >= 0:
            self.scenario_combo.setCurrentIndex(idx)
        self.scenario_combo.blockSignals(False)
        self._scenario_changed()

    def _current_scenario(self) -> Scenario | None:
        key = self.scenario_combo.currentData()
        return next((s for s in self._scenarios if s.key == key), None)

    def _scenario_changed(self) -> None:
        scenario = self._current_scenario()
        if scenario is None:
            self.scenario_name.setText("No scenario selected")
            self.scenario_desc.setText("")
            self.scenario_faults.setText("")
            self.delete_scenario_btn.setEnabled(False)
            return
        self.scenario_name.setText(f"{scenario.name}  ({'built-in' if scenario.builtin else 'custom'})")
        self.scenario_desc.setText(scenario.description)
        self.scenario_faults.setText(
            f"Faults: {scenario.fault_text()}  ·  N1 {scenario.n1_target_pct:.1f} %  ·  T4 target {scenario.t4_target_k:.0f} K  ·  {scenario.preset}"
        )
        self.delete_scenario_btn.setEnabled(not scenario.builtin)

    def _apply_scenario(self) -> None:
        scenario = self._current_scenario()
        if scenario is None:
            return
        self.state.apply_scenario(scenario)
        self._sync_controls_from_engine()
        self.save_message.setText(f"Applied '{scenario.name}'.")

    def _current_preset_name(self, controls) -> str:
        for name, preset in FLIGHT_PRESETS.items():
            if (
                abs(preset["altitude_m"] - controls.altitude_m) < 1.0
                and abs(preset["mach"] - controls.mach) < 0.005
                and abs(preset["isa_deviation_k"] - controls.isa_deviation_k) < 0.1
            ):
                return name
        return "Cruise (35,000 ft, M 0.80)"

    def _save_scenario(self) -> None:
        name = self.save_name_edit.text().strip()
        if not name:
            self.save_message.setText("Enter a scenario name first.")
            return
        snapshot = self.state.sim_snapshot_latest or getattr(self.state.sim.engine, "last_snapshot", None)
        if snapshot is None:
            self.save_message.setText("No simulation snapshot is available yet.")
            return
        faults = {f["fault"]: float(f["severity"]) for f in snapshot.faults}
        controls = snapshot.controls
        scenario = self.state.scenarios.save_custom(
            name=name, faults=faults, t4_target_k=controls.t4_target_k, n1_target_pct=controls.n1_target_pct,
            preset=self._current_preset_name(controls),
            description="User-saved scenario from the current simulation state (SIMULATED).",
        )
        self._populate_scenarios(select_key=scenario.key)
        self.save_name_edit.clear()
        self.save_message.setText(f"Saved custom scenario '{scenario.name}' ({scenario.fault_text()}).")
        self.state.notify(f"Scenario '{scenario.name}' saved to data/processed/scenarios.json")

    def _delete_scenario(self) -> None:
        scenario = self._current_scenario()
        if scenario is None or scenario.builtin:
            return
        if self.state.scenarios.delete_custom(scenario.key):
            self._populate_scenarios(select_key="healthy")
            self.save_message.setText(f"Deleted custom scenario '{scenario.name}'.")
            self.state.notify(f"Scenario '{scenario.name}' deleted.")

    # ------------------------------------------------------------------ buttons
    def _start_clicked(self) -> None:
        state = self.state.sim.state
        if state == STATE_RUNNING:
            return
        if state == STATE_STOPPED:
            self._clear_plots()
            self.state.sim_snapshot_latest = None
            self._last_log_rows = 0
        self.state.sim.start_simulation()
        self.start_btn.setEnabled(False)

    def _pause_clicked(self) -> None:
        self.state.sim.pause_simulation()

    def _stop_clicked(self) -> None:
        self.state.sim.stop_simulation()

    def _reset_clicked(self) -> None:
        self.state.sim.reset_simulation()

    def _speed_changed(self) -> None:
        speed = float(self.speed_combo.currentData())
        self.state.sim.set_speed(speed)
        self.state.update_settings(sim_speed=speed)

    def _sync_speed_from_settings(self) -> None:
        speed = float(self.state.settings.get("sim_speed", 1.0))
        idx = self.speed_combo.findData(speed)
        if idx >= 0 and idx != self.speed_combo.currentIndex():
            self.speed_combo.blockSignals(True)
            self.speed_combo.setCurrentIndex(idx)
            self.speed_combo.blockSignals(False)

    def _n1_changed(self, value: float) -> None:
        self.state.sim_controls(n1_target_pct=float(value))

    def _apply_preset(self) -> None:
        name = self.preset_combo.currentData()
        preset = FLIGHT_PRESETS.get(name)
        if preset:
            self.state.sim_controls(flight_preset=name, **preset)
            self.state.notify(f"Simulation flight condition set to '{name}' (SIMULATED).")

    def _inject_fault(self) -> None:
        key = self.fault_combo.currentData()
        severity = self.fault_severity.value() / 100.0
        if not key or key == "healthy" or severity <= 0:
            self.state.sim.clear_faults()
            self.state.notify("Simulation faults cleared.")
        else:
            self.state.sim.set_fault(key, severity)
            self.state.notify(f"Injected SIMULATED fault '{key}' at {severity * 100:.0f} % into the running simulation.")

    def _clear_faults(self) -> None:
        self.state.sim.clear_faults()
        self.state.notify("Simulation faults cleared.")

    def _sync_controls_from_engine(self) -> None:
        snapshot = self.state.sim_snapshot_latest or getattr(self.state.sim.engine, "last_snapshot", None)
        if snapshot is None:
            return
        self.n1_slider.set_value(snapshot.controls.n1_target_pct)

    def _clear_plots(self) -> None:
        for plot in (self.plot_thrust, self.plot_egt, self.plot_health, self.plot_tsfc):
            plot.clear_data()

    # ------------------------------------------------------------------ relays
    def _on_state(self, state: str) -> None:
        self._sim_state = state
        if state == STATE_RUNNING:
            self.state_chip.set_status("RUNNING")
            self.state_chip.setText("RUNNING")
            self.start_btn.setText("RUNNING")
            self.start_btn.setEnabled(False)
            self.pause_btn.setEnabled(True)
            self.stop_btn.setEnabled(True)
        elif state == STATE_PAUSED:
            self.state_chip.set_status("PAUSED")
            self.start_btn.setText("RESUME")
            self.start_btn.setEnabled(True)
            self.pause_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
        elif state == "reset":
            self.state_chip.set_status("STOPPED")
            self.start_btn.setText("START")
            self.start_btn.setEnabled(True)
            self.pause_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)
            self._clear_plots()
            self.state.sim_snapshot_latest = None
            self._last_log_rows = 0
            self.n1_slider.set_value(self.state.sim.engine.initial_controls.n1_target_pct)
            self._sync_controls_from_engine()
        else:  # stopped
            self.state_chip.set_status("STOPPED")
            self.start_btn.setText("START")
            self.start_btn.setEnabled(True)
            self.pause_btn.setEnabled(False)
            self.stop_btn.setEnabled(False)

    def _on_snapshot(self, snapshot) -> None:
        if snapshot is None:
            return
        self.time_chip.set_value(f"{snapshot.time_s:.1f}")
        self.cycle_chip.set_value(f"{snapshot.cycle}")
        self.n1_chip.set_value(f"{snapshot.n1_pct_actual:.2f}")
        self.schematic.set_snapshot(snapshot)
        # only plot when a session is active (or paused) so preview snapshots at
        # time 0 do not dominate the time history
        if self._sim_state in (STATE_RUNNING, STATE_PAUSED) or snapshot.time_s > 0.0 or len(getattr(self.state.sim.engine, "log", [])) > 0:
            self.plot_thrust.append(snapshot.time_s, {"thrust": snapshot.thrust_kn})
            self.plot_egt.append(snapshot.time_s, {"egt": snapshot.egt_k})
            self.plot_health.append(snapshot.time_s, {"health": snapshot.health_index})
            self.plot_tsfc.append(snapshot.time_s, {"tsfc": snapshot.metrics.tsfc_g_per_kn_s})
        if self._sim_state not in (STATE_RUNNING, STATE_PAUSED):
            self.n1_slider.set_value(snapshot.controls.n1_target_pct)

    def _on_log(self) -> None:
        try:
            with self.state.sim._lock:  # noqa: SLF001
                n_rows = len(self.state.sim.engine.log)
                truncated = bool(self.state.sim.engine.log_truncated)
        except Exception:  # noqa: BLE001
            return
        self.rows_chip.set_value(f"{n_rows:,}")
        if n_rows == self._last_log_rows and n_rows > 0:
            return
        self._last_log_rows = n_rows
        rows = self.state.sim_summary_rows()
        self.log_table.set_data(
            rows,
            columns=[
                ("quantity", "Quantity"), ("unit", "Unit"), ("samples", "Samples"), ("min", "Min"), ("max", "Max"),
                ("mean", "Mean"), ("last", "Last"), ("provenance", "Provenance"),
            ],
            formatters={
                "min": lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else str(v),
                "max": lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else str(v),
                "mean": lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else str(v),
                "last": lambda v: f"{v:,.2f}" if isinstance(v, (int, float)) else str(v),
            },
            stretch_columns=["quantity"],
        )
        if n_rows == 0:
            self.log_note.setText("No samples recorded yet. Press START to begin a run.")
        else:
            self.log_note.setText(
                f"{n_rows:,} recorded samples" + (" (log truncated at the 20,000-sample limit)" if truncated else "")
                + ". Export the full time history with 'Export log CSV'."
            )

    def _export_log(self) -> None:
        frame = self.state.sim_log_frame()
        if frame.empty:
            self.state.notify("No simulation log to export yet — run the simulation first.")
            return
        default = OUTPUT_DIR / f"simulation_log_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Export simulation log", str(default), "CSV files (*.csv)")
        if not path:
            return
        out = export_dataframe_csv(frame, path)
        self.state.notify(f"Simulation log exported ({len(frame):,} samples): {out}")

    def on_show(self) -> None:
        self._on_log()
