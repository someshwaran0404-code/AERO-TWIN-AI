"""Mission Overview page: live engine schematic, gauges, KPI tiles and status."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from dashboard.theme import PALETTE
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    KpiCard,
    ProvenanceTag,
    StatusChip,
    fmt_value,
    make_button,
)
from dashboard.widgets.plot_helpers import GaugeWidget, LivePlot
from digital_twin.engine_visualization import EngineSchematicWidget


class MissionOverviewPage(BasePage):
    navigate_requested = Signal(str)

    def __init__(self, state, parent=None):
        super().__init__(
            "Mission Overview",
            "Live digital twin of the reference turbofan REF-TF-01 (SIMULATED / CALCULATED) and the active NASA C-MAPSS or uploaded dataset.",
            parent,
        )
        self.state = state
        self._snap_index = 0

        self.open_twin_btn = make_button("Open Digital Twin", "primary", slot=lambda: self.navigate_requested.emit("twin"))
        self.open_sim_btn = make_button("Open Simulation", "secondary", slot=lambda: self.navigate_requested.emit("simulation"))
        self.add_header_widget(self.open_sim_btn)
        self.add_header_widget(self.open_twin_btn)

        # ---- KPI row ---------------------------------------------------------
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.kpi_dataset = KpiCard("ACTIVE DATASET", "NOT AVAILABLE", "no dataset loaded", color=PALETTE["blue"], provenance="DATASET")
        self.kpi_fleet = KpiCard("ENGINES / ROWS", "NOT AVAILABLE", "measured data", color=PALETTE["blue"])
        self.kpi_health = KpiCard("TWIN HEALTH INDEX", "100.0 %", "NORMAL  ·  no fault injected", color=PALETTE["green"], provenance="CALCULATED")
        self.kpi_thrust = KpiCard("TWIN NET THRUST", "0.00 kN", "idle", color=PALETTE["accent"], provenance="CALCULATED")
        self.kpi_ai = KpiCard("AI RUL MODEL", "NOT AVAILABLE", "no validated model", color=PALETTE["muted"], provenance="AI-PREDICTED")
        for card in (self.kpi_dataset, self.kpi_fleet, self.kpi_health, self.kpi_thrust, self.kpi_ai):
            kpi_row.addWidget(card, 1)
        self.add_layout(kpi_row)

        # ---- hero row: schematic + gauges/trend -----------------------------
        hero = QHBoxLayout()
        hero.setSpacing(12)

        self.schematic_card = Card("Live Engine Digital Twin — REF-TF-01")
        self.schematic_card.set_subtitle("Two-spool high-bypass turbofan (generic, map-free reference engine). All values are SIMULATED virtual sensors / CALCULATED cycle results.")
        self.schematic = EngineSchematicWidget(animate=True)
        self.schematic.setMinimumHeight(430)
        self.schematic_card.add(self.schematic, 1)
        reset_btn = self.schematic_card.add_header_button("Reset twin", "ghost", slot=self._reset_twin, tooltip="Clear injected faults and restore default cruise controls")
        hero.addWidget(self.schematic_card, 3)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)
        gauges_row = QHBoxLayout()
        gauges_row.setSpacing(12)
        self.gauge_n1 = GaugeWidget(
            "N1 speed", "%", 0.0, 105.0,
            zones=[(0.0, 0.85, PALETTE["green"]), (0.85, 0.95, PALETTE["orange"]), (0.95, 1.0, PALETTE["red"])],
            decimals=1, value=88.0,
        )
        self.gauge_egt = GaugeWidget(
            "Exhaust gas temperature", "K", 600.0, 1400.0,
            zones=[(0.0, 0.85, PALETTE["green"]), (0.85, 0.90, PALETTE["orange"]), (0.90, 1.0, PALETTE["red"])],
            decimals=0, value=1250.0,
        )
        gauges_row.addWidget(self.gauge_n1, 1)
        gauges_row.addWidget(self.gauge_egt, 1)
        right_col.addLayout(gauges_row)

        self.trend_card = Card("Twin health trend")
        self.trend_card.set_subtitle("Health index vs. live twin snapshot index (SIMULATED degradation)")
        self.trend_plot = LivePlot("Health index [%]", ylabel="Health index [%]", xlabel="Snapshot", height=200, window_s=120.0)
        self.trend_plot.add_series("health", "Health index", PALETTE["accent"], width=2.4, fill=0.0)
        self.trend_plot.set_y_range(40.0, 102.0)
        self.trend_plot.add_threshold(92.0, PALETTE["orange"], "WARNING 92")
        self.trend_plot.add_threshold(70.0, PALETTE["red"], "CRITICAL 70")
        self.trend_card.add(self.trend_plot)
        right_col.addWidget(self.trend_card, 1)
        hero.addLayout(right_col, 2)
        self.add_layout(hero)

        # ---- bottom row: dataset info + readiness ---------------------------
        bottom = QHBoxLayout()
        bottom.setSpacing(12)

        self.dataset_card = Card("Active dataset")
        self.dataset_header_chip = StatusChip("NOT AVAILABLE")
        self.dataset_card.add_header_widget(self.dataset_header_chip)
        self.dataset_table = DataTable(min_height=230)
        self.dataset_card.add(self.dataset_table)
        bottom.addWidget(self.dataset_card, 1)

        self.readiness_card = Card("System readiness")
        self.readiness_prov = ProvenanceTag("DATASET")
        self.readiness_card.add_header_widget(self.readiness_prov)
        self.readiness_table = DataTable(min_height=110)
        self.readiness_card.add(self.readiness_table)
        self.readiness_text = QLabel("")
        self.readiness_text.setWordWrap(True)
        self.readiness_text.setObjectName("muted")
        self.readiness_card.add(self.readiness_text)
        quick = QHBoxLayout()
        quick.setSpacing(8)
        self.quick_fd001 = make_button("Load NASA FD001 test", "secondary", slot=lambda: self.state.load_nasa("FD001", "test"))
        self.quick_sample = make_button("Load synthetic sample", "secondary", slot=self.state.load_sample_dataset)
        self.quick_ai = make_button("AI Predictive Maintenance", "primary", slot=lambda: self.navigate_requested.emit("ai"))
        quick.addWidget(self.quick_fd001)
        quick.addWidget(self.quick_sample)
        quick.addStretch(1)
        quick.addWidget(self.quick_ai)
        self.readiness_card.add_layout(quick)
        bottom.addWidget(self.readiness_card, 1)
        self.add_layout(bottom)

        # ---- signals ---------------------------------------------------------
        self.state.twin.snapshot_changed.connect(self._on_snapshot)
        self.state.dataset_changed.connect(self.refresh_from_state)
        self.state.settings_changed.connect(self.refresh_from_state)
        self.state.status_message.connect(self._on_status)

        self._on_snapshot(self.state.twin.last_snapshot)
        self.refresh_from_state()

    # ------------------------------------------------------------------ helpers
    def _on_status(self, message: str) -> None:
        # dataset load failures etc. are reflected through refresh_from_state
        pass

    def _reset_twin(self) -> None:
        self.state.twin.reset()
        self.state.notify("Digital twin reset to default cruise controls with no faults.")

    def on_show(self) -> None:
        self.refresh_from_state()
        self._on_snapshot(self.state.twin.last_snapshot)

    def refresh_from_state(self) -> None:
        ds = self.state.dataset
        if ds is None:
            self.kpi_dataset.set_value("NOT AVAILABLE", "load a dataset in Dataset Manager", color=PALETTE["muted"])
            self.kpi_fleet.set_value("NOT AVAILABLE", "no measured data", color=PALETTE["muted"])
            self.dataset_header_chip.set_status("NOT AVAILABLE")
            self.dataset_table.set_data([], columns=[("item", "Item"), ("value", "Value"), ("prov", "Provenance")])
        else:
            if ds.is_nasa and ds.subset_id:
                short_name = f"{ds.subset_id} · {ds.meta.get('split', '')} split"
            else:
                short_name = ds.name if len(ds.name) <= 22 else ds.name[:20] + "…"
            self.kpi_dataset.set_value(short_name, ds.kind.value, color=PALETTE["blue"])
            self.kpi_fleet.set_value(f"{ds.n_engines:,} / {ds.n_rows:,}", f"engines / rows  ·  {len(ds.channels)} channels", color=PALETTE["blue"])
            self.dataset_header_chip.set_status(ds.validation.status if ds.validation else "NOT VALIDATED")
            rows = ds.info_rows()
            self.dataset_table.set_data(
                [{"item": r["label"], "value": r["value"], "prov": r["provenance"]} for r in rows],
                columns=[("item", "Item"), ("value", "Value"), ("prov", "Provenance")],
                stretch_columns=["value"],
            )

        status = self.state.rul_status()
        if status.get("available"):
            model = (status.get("model") or "").upper()
            self.kpi_ai.set_value(f"{status.get('subset_id')} · {model}", "validated NASA C-MAPSS model", color=PALETTE["green"])
        else:
            self.kpi_ai.set_value("NOT AVAILABLE", "no validated model for this dataset", color=PALETTE["muted"])

        # readiness table
        ai_summary = self.state.models.status_text()
        trained = self.state.models.trained_subsets()
        sim_state = self.state.sim.state
        readiness = [
            {"item": "AI models", "value": ai_summary, "prov": "AI-PREDICTED"},
            {"item": "Current dataset RUL", "value": ("AVAILABLE — " + status.get("message", "")) if status.get("available") else ("NOT AVAILABLE — " + status.get("message", "")), "prov": "AI-PREDICTED" if status.get("available") else "NOT AVAILABLE"},
            {"item": "Trained subsets", "value": ", ".join(trained) if trained else "none", "prov": "DATASET"},
            {"item": "Simulation worker", "value": sim_state.upper(), "prov": "SIMULATED"},
            {"item": "Engine model", "value": "REF-TF-01 generic two-spool high-bypass turbofan (map-free)", "prov": "SIMULATED"},
        ]
        self.readiness_table.set_data(
            readiness,
            columns=[("item", "Check"), ("value", "Status"), ("prov", "Provenance")],
            stretch_columns=["value"],
        )
        self.readiness_text.setText(
            "Provenance: MEASURED values come from the NASA C-MAPSS files or an uploaded file; CALCULATED values come from the "
            "thermodynamic cycle model; AI-PREDICTED values come only from models validated on NASA C-MAPSS; SIMULATED values come "
            "from the digital twin / simulation and never describe a specific real engine; missing data is reported as NOT AVAILABLE."
        )
        self.trend_card.setVisible(True)

    def _on_snapshot(self, snapshot) -> None:
        if snapshot is None:
            return
        hi = float(snapshot.health_index)
        status = snapshot.health_status
        color = {"NORMAL": PALETTE["green"], "WARNING": PALETTE["orange"], "CRITICAL": PALETTE["red"]}.get(status, PALETTE["muted"])
        fault_text = "; ".join(snapshot.fault_labels) if snapshot.fault_labels else "no fault injected"
        self.kpi_health.set_value(f"{hi:.1f} %", f"{status}  ·  {fault_text}", color=color)
        self.kpi_thrust.set_value(
            f"{snapshot.thrust_kn:.2f} kN",
            f"N1 {snapshot.n1_pct_actual:.1f} %  ·  fuel {snapshot.fuel_flow_kg_s:.3f} kg/s  ·  {snapshot.operating_mode}",
            color=PALETTE["accent"],
        )
        self.schematic.set_snapshot(snapshot)
        readings = snapshot.sensor_readings or {}
        egt = readings.get("EGT")
        n1 = readings.get("N1_PCT")
        self.gauge_n1.set_value(n1.value if n1 is not None else snapshot.n1_pct_actual)
        self.gauge_egt.set_value(egt.value if egt is not None else snapshot.egt_k)
        self._snap_index += 1
        self.trend_plot.append(float(self._snap_index), {"health": hi})
