"""Performance Analysis page: cycle station analysis, operating sweeps and measured dataset charts."""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QTabWidget, QVBoxLayout, QWidget

from core.engine_model import EngineLimitError
from dashboard.theme import PALETTE, SERIES_COLORS
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    StatusChip,
    combo_box,
    fit_combo,
    form_label,
    make_button,
)
from dashboard.widgets.plot_helpers import make_plot, plot_curve
from reports.report_generator import dataset_stat_rows


def _reset_plot(plot) -> None:
    try:
        plot.clear()
    except Exception:  # noqa: BLE001
        pass
    try:
        legend = plot.getPlotItem().legend
        if legend is not None:
            legend.clear()
    except Exception:  # noqa: BLE001
        pass


SWEEP_N1_VALUES = [40.0, 45.0, 50.0, 55.0, 60.0, 65.0, 70.0, 75.0, 80.0, 85.0, 88.0, 92.0, 96.0, 100.0, 105.0]


class PerformancePage(BasePage):
    def __init__(self, state, parent=None):
        super().__init__(
            "Performance Analysis",
            "Gas-path station analysis, degraded-vs-healthy comparison, operating sweeps from the twin, and measured channel charts from the active dataset.",
            parent,
        )
        self.state = state
        self._sweep_rows: list[dict] = []

        self.tabs = QTabWidget()
        self.add(self.tabs)

        # ================================================================ Tab 1
        self.twin_tab = QWidget()
        twin_layout = QVBoxLayout(self.twin_tab)
        twin_layout.setContentsMargins(12, 12, 12, 12)
        twin_layout.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.summary_label = QLabel("")
        self.summary_label.setWordWrap(True)
        self.summary_label.setStyleSheet("font-weight: 600;")
        self.refresh_btn = make_button("Refresh from twin", "ghost", slot=self.refresh_twin)
        self.sweep_btn = make_button("Run operating sweep", "primary", slot=self.run_sweep, tooltip="Sweep N1 from 40 % to 105 % at the current altitude, Mach, T4 target and injected faults")
        bar.addWidget(self.summary_label, 1)
        bar.addWidget(self.refresh_btn)
        bar.addWidget(self.sweep_btn)
        twin_layout.addLayout(bar)

        tables_row = QHBoxLayout()
        tables_row.setSpacing(12)
        self.station_card = Card("Gas-path station table", "CALCULATED by the two-spool cycle model at the current twin controls.")
        self.station_table = DataTable(min_height=300, max_height=360)
        self.station_card.add(self.station_table)
        tables_row.addWidget(self.station_card, 5)
        self.comparison_card = Card("Degraded vs healthy baseline", "Difference between the current (possibly faulted) cycle and a healthy engine at the same controls and N1.")
        self.comparison_table = DataTable(min_height=300, max_height=360)
        self.comparison_card.add(self.comparison_table)
        tables_row.addWidget(self.comparison_card, 4)
        twin_layout.addLayout(tables_row)

        sweep_card = Card("Operating sweep", "Net thrust, TSFC and EGT vs N1 corrected speed. Computed with the current flight condition, T4 target (auto-fuel) and active SIMULATED faults.")
        plots_row = QHBoxLayout()
        plots_row.setSpacing(10)
        self.sweep_thrust_plot = make_plot("Net thrust vs N1", "N1 corrected [%]", "Net thrust [kN]", height=230)
        self.sweep_tsfc_plot = make_plot("TSFC vs N1", "N1 corrected [%]", "TSFC [g/(kN·s)]", height=230)
        self.sweep_egt_plot = make_plot("EGT vs N1", "N1 corrected [%]", "EGT [K]", height=230)
        for plot in (self.sweep_thrust_plot, self.sweep_tsfc_plot, self.sweep_egt_plot):
            plot.setMinimumWidth(260)
            plots_row.addWidget(plot, 1)
        sweep_card.add_layout(plots_row)
        self.sweep_status = QLabel("Run the sweep to compute the operating line of the current twin configuration.")
        self.sweep_status.setObjectName("muted")
        self.sweep_status.setWordWrap(True)
        sweep_card.add(self.sweep_status)
        self.sweep_table = DataTable(min_height=200, max_height=280)
        sweep_card.add(self.sweep_table)
        twin_layout.addWidget(sweep_card)
        self.tabs.addTab(self.twin_tab, "Cycle performance (twin)")

        # ================================================================ Tab 2
        self.data_tab = QWidget()
        data_layout = QVBoxLayout(self.data_tab)
        data_layout.setContentsMargins(12, 12, 12, 12)
        data_layout.setSpacing(12)

        self.data_status = QLabel("")
        self.data_status.setWordWrap(True)
        self.data_status.setObjectName("muted")
        data_layout.addWidget(self.data_status)

        sel_row = QHBoxLayout()
        sel_row.setSpacing(8)
        self.engine_combo = fit_combo(combo_box([]), 10)
        self.channel_combo = fit_combo(combo_box([]), 22)
        self.plot_channel_btn = make_button("Plot channel", "primary", slot=self.plot_measured_channel)
        sel_row.addWidget(form_label("Engine / unit"))
        sel_row.addWidget(self.engine_combo)
        sel_row.addSpacing(10)
        sel_row.addWidget(form_label("Channel"))
        sel_row.addWidget(self.channel_combo, 1)
        sel_row.addWidget(self.plot_channel_btn)
        data_layout.addLayout(sel_row)

        measured_row = QHBoxLayout()
        measured_row.setSpacing(12)
        self.measured_card = Card("Measured channel vs cycle", "MEASURED values from the active dataset, plotted in stored units without alteration.")
        self.measured_plot = make_plot("", "Cycle", "", height=320)
        self.measured_card.add(self.measured_plot)
        self.measured_note = QLabel("")
        self.measured_note.setObjectName("muted")
        self.measured_note.setWordWrap(True)
        self.measured_card.add(self.measured_note)
        measured_row.addWidget(self.measured_card, 1)
        self.measured_stats_card = Card("Selected channel statistics")
        self.measured_stats_table = DataTable(min_height=240, max_height=320)
        self.measured_stats_card.add(self.measured_stats_table)
        self.measured_stats_card.body.addStretch(1)
        measured_row.addWidget(self.measured_stats_card, 1)
        data_layout.addLayout(measured_row)

        stats_card = Card("All-channel statistics for the active dataset")
        self.stats_table = DataTable(min_height=220, max_height=340)
        stats_card.add(self.stats_table)
        data_layout.addWidget(stats_card)
        self.tabs.addTab(self.data_tab, "Measured dataset analysis")

        # ---- signals ---------------------------------------------------------
        self.state.twin.snapshot_changed.connect(self._on_snapshot)
        self.state.dataset_changed.connect(self.refresh_from_state)
        self.refresh_from_state()
        self._on_snapshot(self.state.twin.last_snapshot)

    # ------------------------------------------------------------- twin tab
    def refresh_twin(self) -> None:
        self._on_snapshot(self.state.twin.last_snapshot)
        self.state.notify("Performance tables refreshed from the current twin snapshot.")

    def _on_snapshot(self, snapshot) -> None:
        if snapshot is None:
            return
        self.station_table.set_data(
            snapshot.result.station_table(),
            columns=[
                ("station", "Station"), ("description", "Description"), ("temperature_k", "T [K]"),
                ("temperature_c", "T [°C]"), ("pressure_kpa", "P [kPa]"), ("provenance", "Provenance"),
            ],
            formatters={
                "temperature_k": lambda v: f"{v:,.1f}" if isinstance(v, (int, float)) else str(v),
                "temperature_c": lambda v: f"{v:,.1f}" if isinstance(v, (int, float)) else str(v),
                "pressure_kpa": lambda v: f"{v:,.1f}" if isinstance(v, (int, float)) else str(v),
            },
            stretch_columns=["description"],
        )
        self.comparison_table.set_data(
            snapshot.comparison_rows(),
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
        c = snapshot.controls
        self.summary_label.setText(
            f"REF-TF-01 at N1 {snapshot.n1_pct_actual:.1f} %  ·  altitude {c.altitude_m:,.0f} m  ·  Mach {c.mach:.2f}  ·  "
            f"ISA {c.isa_deviation_k:+.0f} K  ·  thrust {snapshot.thrust_kn:.2f} kN  ·  EGT {snapshot.egt_k:.1f} K  ·  "
            f"TSFC {snapshot.metrics.tsfc_g_per_kn_s:.1f} g/(kN·s)  ·  health {snapshot.health_index:.1f} % ({snapshot.health_status})."
        )

    def run_sweep(self) -> list[dict]:
        """Compute a real N1 sweep with the twin model (does not modify the live twin)."""
        snapshot = self.state.twin.last_snapshot
        if snapshot is None:
            return []
        controls = snapshot.controls
        try:
            twin = copy.deepcopy(self.state.twin.twin)
        except Exception:  # noqa: BLE001
            from digital_twin.twin_engine import TwinEngine

            twin = TwinEngine()
            twin.set_faults({f["fault"]: float(f["severity"]) for f in snapshot.faults})
        rows: list[dict] = []
        for n1 in SWEEP_N1_VALUES:
            point_controls = replace(controls, n1_target_pct=float(n1), auto_fuel=True)
            try:
                snap = twin.compute(point_controls)
            except EngineLimitError:
                continue
            rows.append(
                {
                    "n1_pct": float(n1),
                    "thrust_kn": float(snap.thrust_kn),
                    "tsfc": float(snap.metrics.tsfc_g_per_kn_s),
                    "egt_k": float(snap.egt_k),
                    "t4_k": float(snap.t4_k),
                    "fuel_kg_s": float(snap.fuel_flow_kg_s),
                    "health_index": float(snap.health_index),
                    "health_status": snap.health_status,
                    "flags": snap.flags_text,
                }
            )
        self._sweep_rows = rows
        self._update_sweep_views(controls, snapshot)
        return rows

    def _update_sweep_views(self, controls, snapshot) -> None:
        rows = self._sweep_rows
        for plot in (self.sweep_thrust_plot, self.sweep_tsfc_plot, self.sweep_egt_plot):
            _reset_plot(plot)
        if not rows:
            self.sweep_status.setText("No sweep points could be solved at the current flight condition.")
            self.sweep_table.set_data([], columns=[])
            return
        n1 = np.array([r["n1_pct"] for r in rows])
        plot_curve(self.sweep_thrust_plot, n1, [r["thrust_kn"] for r in rows], "Net thrust", SERIES_COLORS[0], width=2.4)
        plot_curve(self.sweep_tsfc_plot, n1, [r["tsfc"] for r in rows], "TSFC", SERIES_COLORS[4], width=2.4)
        plot_curve(self.sweep_egt_plot, n1, [r["egt_k"] for r in rows], "EGT", SERIES_COLORS[2], width=2.4)
        self.sweep_egt_plot.plot(
            [float(n1.min()), float(n1.max())], [1320.0, 1320.0],
            pen={"color": PALETTE["red"], "width": 1.4, "style": Qt.PenStyle.DashLine},
        )
        # mark the current operating point
        for plot, key in ((self.sweep_thrust_plot, "thrust_kn"), (self.sweep_tsfc_plot, "tsfc"), (self.sweep_egt_plot, "egt_k")):
            nearest = min(rows, key=lambda r: abs(r["n1_pct"] - snapshot.n1_pct_actual))
            plot.plot([nearest["n1_pct"]], [nearest[key]], pen=None, symbol="o", symbolSize=9, symbolBrush=PALETTE["accent"], symbolPen=PALETTE["card"])
        fault_text = "; ".join(snapshot.fault_labels) if snapshot.fault_labels else "no faults"
        self.sweep_status.setText(
            f"{len(rows)} solved points · N1 40–105 % at altitude {controls.altitude_m:,.0f} m, Mach {controls.mach:.2f}, "
            f"ISA {controls.isa_deviation_k:+.0f} K, T4 target {controls.t4_target_k:.0f} K (auto-fuel), faults: {fault_text}. "
            f"Circled point = nearest solved N1 to the current twin speed ({snapshot.n1_pct_actual:.2f} %); dashed line = EGT limit 1320 K. Values are CALCULATED."
        )
        self.sweep_table.set_data(
            rows,
            columns=[
                ("n1_pct", "N1 [%]"), ("thrust_kn", "Thrust [kN]"), ("tsfc", "TSFC [g/(kN·s)]"), ("egt_k", "EGT [K]"),
                ("t4_k", "T4 [K]"), ("fuel_kg_s", "Fuel [kg/s]"), ("health_index", "Health [%]"), ("health_status", "Status"), ("flags", "Flags"),
            ],
            formatters={
                "n1_pct": lambda v: f"{v:.0f}", "thrust_kn": lambda v: f"{v:.2f}", "tsfc": lambda v: f"{v:.2f}",
                "egt_k": lambda v: f"{v:.1f}", "t4_k": lambda v: f"{v:.0f}", "fuel_kg_s": lambda v: f"{v:.4f}",
                "health_index": lambda v: f"{v:.1f}",
            },
            stretch_columns=["flags"],
        )

    # ------------------------------------------------------------- dataset tab
    def refresh_from_state(self) -> None:
        ds = self.state.dataset
        self.engine_combo.blockSignals(True)
        self.channel_combo.blockSignals(True)
        self.engine_combo.clear()
        self.channel_combo.clear()
        if ds is None:
            self.data_status.setText("NOT AVAILABLE — no dataset is loaded. Load NASA C-MAPSS, a processed dataset or a custom upload on the Dataset Manager page.")
            self.measured_note.setText("No measured data available.")
            self.measured_stats_table.set_data([], columns=[])
            self.stats_table.set_data([], columns=[])
            self._reset_measured_plot()
            self.engine_combo.blockSignals(False)
            self.channel_combo.blockSignals(False)
            self.plot_channel_btn.setEnabled(False)
            return
        self.plot_channel_btn.setEnabled(True)
        for engine_id in ds.engine_ids:
            self.engine_combo.addItem(f"Engine {engine_id}", engine_id)
        for channel in ds.channels:
            self.channel_combo.addItem(f"{channel.label} [{channel.unit}]  ·  column '{channel.column}'", channel.column)
        self.engine_combo.blockSignals(False)
        self.channel_combo.blockSignals(False)
        self.data_status.setText(
            f"Active dataset '{ds.name}' · {ds.kind.value} · {ds.n_engines} engine(s) · {ds.n_rows:,} rows · {len(ds.channels)} channels. "
            "Charts show MEASURED / uploaded values in their stored units."
        )
        stats = dataset_stat_rows(ds)
        self.stats_table.set_data(
            stats,
            columns=[
                ("column", "Column"), ("symbol", "Symbol"), ("label", "Description"), ("unit", "Unit"),
                ("min", "Min"), ("max", "Max"), ("mean", "Mean"), ("std", "Std"), ("missing", "Missing"),
            ],
            formatters={
                "min": lambda v: f"{v:,.3f}", "max": lambda v: f"{v:,.3f}", "mean": lambda v: f"{v:,.3f}", "std": lambda v: f"{v:,.3f}",
            },
            stretch_columns=["label"],
        )
        self.engine_combo.setCurrentIndex(0)
        self.channel_combo.setCurrentIndex(0)
        self.plot_measured_channel()

    def _reset_measured_plot(self) -> None:
        _reset_plot(self.measured_plot)

    def plot_measured_channel(self) -> None:
        ds = self.state.dataset
        if ds is None:
            return
        engine_id = self.engine_combo.currentData()
        column = self.channel_combo.currentData()
        if engine_id is None or column is None:
            return
        frame = ds.engine_frame(engine_id)
        spec = ds.channel(column)
        if frame.empty or column not in frame.columns:
            self._reset_measured_plot()
            self.measured_note.setText("NOT AVAILABLE — selected channel or engine is missing from the dataset.")
            return
        x_col = ds.cycle_column if ds.cycle_column and ds.cycle_column in frame.columns else None
        x = frame[x_col].to_numpy(dtype=float) if x_col else np.arange(1, len(frame) + 1, dtype=float)
        y = frame[column].to_numpy(dtype=float)
        mask = np.isfinite(x) & np.isfinite(y)
        self._reset_measured_plot()
        self.measured_plot.getPlotItem().setTitle(
            f"{spec.label if spec else column}  ·  Engine {engine_id}", color=PALETTE["text"], size="10.5pt"
        )
        self.measured_plot.setLabel("bottom", "Cycle" if x_col else "Row index", color="#54677e")
        self.measured_plot.setLabel("left", f"{spec.label if spec else column} [{spec.unit if spec else ''}]", color="#54677e")
        faded = np.where(mask)[0]
        plot_curve(self.measured_plot, x[faded], y[faded], spec.label if spec else column, SERIES_COLORS[0], width=2.0)
        self.measured_note.setText(
            f"Engine {engine_id}: {int(mask.sum()):,} of {len(frame):,} rows plotted"
            + (f" (cycle {int(np.nanmin(x))}–{int(np.nanmax(x))})" if x_col else "")
            + f". Source column '{column}'" + (f" (stored unit: {spec.unit})." if spec else ".")
            + " Values are MEASURED / uploaded as stored."
        )
        y_valid = y[mask]
        x_valid = x[mask]
        if y_valid.size:
            idx_max = int(np.argmax(y_valid))
            idx_min = int(np.argmin(y_valid))
            stat_rows = [
                {"metric": "Count", "value": f"{y_valid.size:,}"},
                {"metric": "Missing / non-numeric", "value": f"{int(len(frame) - y_valid.size):,}"},
                {"metric": "Minimum", "value": f"{y_valid.min():,.4f}"},
                {"metric": "Maximum", "value": f"{y_valid.max():,.4f}"},
                {"metric": "Mean", "value": f"{y_valid.mean():,.4f}"},
                {"metric": "Std (sample)", "value": f"{y_valid.std(ddof=1):,.4f}" if y_valid.size > 1 else "NOT AVAILABLE"},
                {"metric": "Latest value", "value": f"{y_valid[-1]:,.4f}"},
                {"metric": "Change last - first", "value": f"{y_valid[-1] - y_valid[0]:+,.4f}"},
                {"metric": "Cycle at minimum", "value": f"{x_valid[idx_min]:,.0f}"},
                {"metric": "Cycle at maximum", "value": f"{x_valid[idx_max]:,.0f}"},
            ]
            self.measured_stats_table.set_data(
                stat_rows, columns=[("metric", "Statistic"), ("value", "Value")], stretch_columns=["value"],
            )
        else:
            self.measured_stats_table.set_data([], columns=[("metric", "Statistic"), ("value", "Value")])

    def on_show(self) -> None:
        self._on_snapshot(self.state.twin.last_snapshot)
