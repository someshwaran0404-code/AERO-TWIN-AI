"""Engine Digital Twin page: interactive reference turbofan with gauges, controls and faults."""
from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from dashboard.theme import PALETTE
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    LabeledSlider,
    StatusChip,
    combo_box,
    fit_combo,
    form_label,
    make_button,
)
from dashboard.widgets.plot_helpers import GaugeWidget, LivePlot
from digital_twin.engine_visualization import EngineSchematicWidget
from simulation.operating_conditions import FLIGHT_PRESETS


class DigitalTwinPage(BasePage):
    navigate_requested = Signal(str)

    def __init__(self, state, parent=None):
        super().__init__(
            "Engine Digital Twin",
            "Interactive REF-TF-01 two-spool turbofan: move the controls or inject a SIMULATED fault and watch the cycle model, virtual sensors and health index respond.",
            parent,
        )
        self.state = state
        self._snap_index = 0
        self._applying = False

        self.health_chip = StatusChip("NORMAL")
        self.health_detail = QLabel("HI 100.0 %")
        self.health_detail.setStyleSheet("font-weight: 700; font-size: 13px;")
        self.add_header_widget(self.health_detail)
        self.add_header_widget(self.health_chip)
        self.add_header_widget(make_button("Run fault diagnosis", "secondary", slot=self._run_diagnosis))
        self.add_header_widget(make_button("Reset twin", "ghost", slot=self._reset_twin))

        # ---- hero row --------------------------------------------------------
        hero = QHBoxLayout()
        hero.setSpacing(12)
        self.schematic_card = Card("Turbofan REF-TF-01 — live schematic")
        self.schematic_card.set_subtitle("SIMULATED virtual sensor readings and CALCULATED cycle results. The drawing responds to N1, T4, EGT, thrust and component health.")
        self.schematic = EngineSchematicWidget(animate=True)
        self.schematic.setMinimumHeight(420)
        self.schematic_card.add(self.schematic, 1)
        hero.addWidget(self.schematic_card, 3)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)
        gauges = QHBoxLayout()
        gauges.setSpacing(12)
        self.gauge_oil = GaugeWidget(
            "Oil pressure", "bar", 0.0, 6.0,
            zones=[(0.0, 0.25, PALETTE["red"]), (0.25, 0.82, PALETTE["green"]), (0.82, 1.0, PALETTE["orange"])],
            decimals=2, value=3.3,
        )
        self.gauge_fuel = GaugeWidget(
            "Fuel flow", "kg/s", 0.0, 1.0,
            zones=[(0.0, 0.70, PALETTE["green"]), (0.70, 0.90, PALETTE["orange"]), (0.90, 1.0, PALETTE["red"])],
            decimals=3, value=0.30,
        )
        gauges.addWidget(self.gauge_oil, 1)
        gauges.addWidget(self.gauge_fuel, 1)
        right_col.addLayout(gauges)

        self.trend_card = Card("Twin trend — EGT and T4")
        self.trend_plot = LivePlot("Temperature [K]", ylabel="Temperature [K]", xlabel="Snapshot", height=210, window_s=120.0)
        self.trend_plot.add_series("egt", "EGT (virtual sensor)", PALETTE["orange"], width=2.3)
        self.trend_plot.add_series("t4", "T4 turbine inlet", PALETTE["red"], width=2.0, dash=True)
        self.trend_plot.add_threshold(1320.0, PALETTE["red"], "EGT limit 1320 K")
        self.trend_card.add(self.trend_plot)
        right_col.addWidget(self.trend_card, 1)
        hero.addLayout(right_col, 2)
        self.add_layout(hero)

        # ---- controls + faults ----------------------------------------------
        row2 = QHBoxLayout()
        row2.setSpacing(12)

        controls_card = Card("Engine controls", "Changes are solved immediately by the thermodynamic cycle model.")
        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.preset_combo = fit_combo(combo_box(list(FLIGHT_PRESETS.keys()), current="Cruise (35,000 ft, M 0.80)"), 16)
        apply_preset_btn = make_button("Apply flight preset", "secondary", slot=self._apply_preset)
        preset_row.addWidget(form_label("Flight condition"))
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(apply_preset_btn)
        controls_card.add_layout(preset_row)

        grid = QGridLayout()
        grid.setHorizontalSpacing(18)
        grid.setVerticalSpacing(8)
        self.n1_slider = LabeledSlider("N1 corrected speed target", 25.0, 105.0, 88.0, decimals=1, unit="%", step=0.5)
        self.alt_slider = LabeledSlider("Altitude", 0.0, 12500.0, 10668.0, decimals=0, unit="m", step=100.0)
        self.mach_slider = LabeledSlider("Mach number", 0.0, 0.88, 0.80, decimals=2, step=0.01)
        self.isa_slider = LabeledSlider("ISA deviation", -40.0, 40.0, 0.0, decimals=0, unit="K", step=1.0)
        grid.addWidget(self.n1_slider, 0, 0)
        grid.addWidget(self.alt_slider, 0, 1)
        grid.addWidget(self.mach_slider, 1, 0)
        grid.addWidget(self.isa_slider, 1, 1)
        controls_card.add_layout(grid)

        fuel_row = QHBoxLayout()
        fuel_row.setSpacing(18)
        self.auto_fuel_check = QCheckBox("Auto-fuel schedule (hold T4 target)")
        self.auto_fuel_check.setChecked(True)
        self.t4_slider = LabeledSlider("T4 target (auto-fuel)", 900.0, 1850.0, 1680.0, decimals=0, unit="K", step=5.0)
        self.fuel_slider = LabeledSlider("Fuel flow (manual)", 0.05, 1.50, 0.30, decimals=3, unit="kg/s", step=0.005)
        fuel_row.addWidget(self.auto_fuel_check, 0)
        fuel_row.addWidget(self.t4_slider, 1)
        fuel_row.addWidget(self.fuel_slider, 1)
        controls_card.add_layout(fuel_row)
        self.fuel_slider.setEnabled(False)

        self.control_info = QLabel("")
        self.control_info.setObjectName("muted")
        self.control_info.setWordWrap(True)
        controls_card.add(self.control_info)
        row2.addWidget(controls_card, 2)

        fault_card = Card("Fault injection (SIMULATED)")
        self._fault_rows = self.state.twin.fault_library_rows()
        self.fault_combo = fit_combo(combo_box([(f"{row['label']}  ·  {row['kind']}", row["key"]) for row in self._fault_rows], current="compressor_efficiency"), 18)
        self.fault_desc = QLabel("")
        self.fault_desc.setWordWrap(True)
        self.fault_desc.setObjectName("muted")
        self.fault_severity = LabeledSlider("Severity", 0.0, 100.0, 60.0, decimals=0, unit="%", step=1.0)
        fault_buttons = QHBoxLayout()
        fault_buttons.setSpacing(8)
        self.inject_btn = make_button("Inject fault", "warn", slot=self._inject_fault)
        self.clear_faults_btn = make_button("Clear faults", "ghost", slot=self._clear_faults)
        fault_buttons.addWidget(self.inject_btn)
        fault_buttons.addWidget(self.clear_faults_btn)
        fault_buttons.addStretch(1)
        fault_card.add(self.fault_combo)
        fault_card.add(self.fault_desc)
        fault_card.add(self.fault_severity)
        fault_card.add_layout(fault_buttons)
        self.active_faults_label = QLabel("Active faults: none")
        self.active_faults_label.setWordWrap(True)
        self.active_faults_label.setStyleSheet("font-weight: 600;")
        fault_card.add(self.active_faults_label)
        fault_card.body.addStretch(1)
        row2.addWidget(fault_card, 1)
        self.add_layout(row2)

        # ---- sensors + comparison -------------------------------------------
        row3 = QHBoxLayout()
        row3.setSpacing(12)
        self.sensors_card = Card("Virtual sensor readings (SIMULATED)")
        self.sensors_card.set_subtitle("17 virtual channels produced by the twin (gas path, oil, speed, performance, vibration).")
        self.sensors_table = DataTable(min_height=300, max_height=420)
        self.sensors_card.add(self.sensors_table)
        row3.addWidget(self.sensors_card, 1)

        self.compare_card = Card("Degradation vs healthy baseline")
        self.compare_card.set_subtitle("Healthy engine solved at the same controls and N1.")
        self.compare_table = DataTable(min_height=230, max_height=320)
        self.compare_card.add(self.compare_table)
        self.component_label = QLabel("")
        self.component_label.setWordWrap(True)
        self.component_label.setObjectName("muted")
        self.compare_card.add(self.component_label)
        row3.addWidget(self.compare_card, 1)
        self.add_layout(row3)

        # ---- signals ---------------------------------------------------------
        self.n1_slider.valueChanged.connect(lambda v: self._control_changed("n1_target_pct", v))
        self.alt_slider.valueChanged.connect(lambda v: self._control_changed("altitude_m", v))
        self.mach_slider.valueChanged.connect(lambda v: self._control_changed("mach", v))
        self.isa_slider.valueChanged.connect(lambda v: self._control_changed("isa_deviation_k", v))
        self.t4_slider.valueChanged.connect(lambda v: self._control_changed("t4_target_k", v))
        self.fuel_slider.valueChanged.connect(lambda v: self._control_changed("fuel_flow_kg_s", v))
        self.auto_fuel_check.toggled.connect(self._auto_fuel_toggled)
        self.fault_combo.currentIndexChanged.connect(self._update_fault_description)

        self.state.twin.snapshot_changed.connect(self._on_snapshot)
        self._update_fault_description()
        self._on_snapshot(self.state.twin.last_snapshot)

    # ------------------------------------------------------------------ actions
    def _control_changed(self, key: str, value) -> None:
        if self._applying:
            return
        self._applying = True
        try:
            self.state.twin.set_controls(**{key: float(value)})
        except Exception as exc:  # noqa: BLE001
            self.state.notify(f"Twin control error: {exc}")
        finally:
            self._applying = False

    def _auto_fuel_toggled(self, checked: bool) -> None:
        if self._applying:
            return
        self.fuel_slider.setEnabled(not checked)
        self.t4_slider.setEnabled(checked)
        self._control_changed("auto_fuel", bool(checked))

    def _apply_preset(self) -> None:
        name = self.preset_combo.currentData()
        preset = FLIGHT_PRESETS.get(name)
        if not preset:
            return
        self._applying = True
        try:
            self.state.twin.set_controls(**preset)
        except Exception as exc:  # noqa: BLE001
            self.state.notify(f"Could not apply preset: {exc}")
        finally:
            self._applying = False
        self.state.notify(f"Twin flight condition set to '{name}'.")

    def _update_fault_description(self) -> None:
        key = self.fault_combo.currentData()
        row = next((r for r in self._fault_rows if r["key"] == key), None)
        if row is None:
            self.fault_desc.setText("")
            return
        self.fault_desc.setText(f"{row['description']}  ({row['kind']} fault)")
        self.inject_btn.setEnabled(key != "healthy")
        self.fault_severity.setEnabled(key != "healthy")

    def _inject_fault(self) -> None:
        key = self.fault_combo.currentData()
        if not key or key == "healthy":
            return
        severity = self.fault_severity.value() / 100.0
        if severity <= 0.0:
            self.state.twin.clear_faults()
        else:
            self.state.twin.set_fault(key, severity)
        self.state.notify(f"Injected SIMULATED fault '{key}' at {severity * 100:.0f} % severity into the digital twin.")

    def _clear_faults(self) -> None:
        self.state.twin.clear_faults()
        self.state.notify("Twin faults cleared.")

    def _reset_twin(self) -> None:
        self.state.twin.reset()
        self._applying = True
        try:
            self.state.twin.set_controls(
                **FLIGHT_PRESETS["Cruise (35,000 ft, M 0.80)"], auto_fuel=True, t4_target_k=1680.0,
                compressor_efficiency_mult=1.0, turbine_efficiency_mult=1.0,
            )
        finally:
            self._applying = False
        self.state.notify("Digital twin reset to the nominal cruise point with no faults.")

    def _run_diagnosis(self) -> None:
        self.state.run_diagnosis("twin")
        self.navigate_requested.emit("diagnosis")

    # ------------------------------------------------------------------ updates
    def _on_snapshot(self, snapshot) -> None:
        if snapshot is None:
            return
        status = snapshot.health_status
        color = {"NORMAL": PALETTE["green"], "WARNING": PALETTE["orange"], "CRITICAL": PALETTE["red"]}.get(status, PALETTE["muted"])
        self.health_chip.set_status(status)
        self.health_detail.setText(f"HI {snapshot.health_index:.1f} %")
        self.health_detail.setStyleSheet(f"font-weight: 700; font-size: 13px; color: {color};")
        self.schematic.set_snapshot(snapshot)

        readings = snapshot.sensor_readings or {}
        oil = readings.get("OIL_P")
        self.gauge_oil.set_value(oil.value / 1.0e5 if oil is not None else 0.0, animate=False)
        fuel = readings.get("FUEL")
        self.gauge_fuel.set_value(fuel.value if fuel is not None else snapshot.fuel_flow_kg_s, animate=False)
        egt = readings.get("EGT")
        self._snap_index += 1
        self.trend_plot.append(
            float(self._snap_index),
            {"egt": egt.value if egt is not None else snapshot.egt_k, "t4": snapshot.t4_k},
        )

        # sync controls back to the (clamped) twin controls
        c = snapshot.controls
        self._applying = True
        try:
            self.n1_slider.set_value(c.n1_target_pct)
            self.alt_slider.set_value(c.altitude_m)
            self.mach_slider.set_value(c.mach)
            self.isa_slider.set_value(c.isa_deviation_k)
            self.t4_slider.set_value(c.t4_target_k)
            self.fuel_slider.set_value(c.fuel_flow_kg_s)
            self.auto_fuel_check.blockSignals(True)
            self.auto_fuel_check.setChecked(bool(c.auto_fuel))
            self.auto_fuel_check.blockSignals(False)
            self.fuel_slider.setEnabled(not c.auto_fuel)
            self.t4_slider.setEnabled(bool(c.auto_fuel))
        finally:
            self._applying = False

        self.control_info.setText(
            f"Operating mode: {snapshot.operating_mode}  ·  N1 actual {snapshot.n1_pct_actual:.2f} %  ·  "
            f"Net thrust {snapshot.thrust_kn:.2f} kN  ·  EGT {snapshot.egt_k:.1f} K  ·  TSFC {snapshot.metrics.tsfc_g_per_kn_s:.1f} g/(kN·s)  ·  "
            f"Fuel {snapshot.fuel_flow_kg_s:.4f} kg/s.  Limit flags: {snapshot.flags_text}."
        )
        faults_text = "; ".join(snapshot.fault_labels) if snapshot.fault_labels else "none"
        self.active_faults_label.setText(f"Active faults (SIMULATED): {faults_text}")

        # virtual sensors table
        rows = []
        for key, r in readings.items():
            rows.append({"key": key, "sensor": r.label, "unit": r.unit, "value": round(float(r.value), 4), "group": r.group, "prov": r.provenance})
        self.sensors_table.set_data(
            rows,
            columns=[("key", "Key"), ("sensor", "Sensor"), ("value", "Value"), ("unit", "Unit"), ("group", "Group"), ("prov", "Provenance")],
            stretch_columns=["sensor"],
        )

        # comparison against healthy baseline
        comp_rows = snapshot.comparison_rows()
        self.compare_table.set_data(
            [
                {
                    "parameter": r["parameter"], "unit": r["unit"], "baseline": r["baseline"], "current": r["current"],
                    "delta": r["delta"], "delta_pct": r["delta_pct"],
                }
                for r in comp_rows
            ],
            columns=[
                ("parameter", "Parameter"), ("unit", "Unit"), ("baseline", "Healthy"), ("current", "Current"),
                ("delta", "Delta"), ("delta_pct", "Delta [%]"),
            ],
            formatters={
                "baseline": lambda v: f"{v:,.3f}" if isinstance(v, (int, float)) else str(v),
                "current": lambda v: f"{v:,.3f}" if isinstance(v, (int, float)) else str(v),
                "delta": lambda v: f"{v:+,.3f}" if isinstance(v, (int, float)) else str(v),
                "delta_pct": lambda v: f"{v:+.2f}" if isinstance(v, (int, float)) else str(v),
            },
            stretch_columns=["parameter"],
        )
        comp_health = snapshot.component_health or {}
        self.component_label.setText(
            "Component health multipliers: "
            + ", ".join(f"{name} {value:.3f}" for name, value in comp_health.items())
            + ".  Values below 1.000 indicate SIMULATED degradation of that component."
        )

    def on_show(self) -> None:
        self._on_snapshot(self.state.twin.last_snapshot)
