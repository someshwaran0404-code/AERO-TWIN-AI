"""AI Predictive Maintenance page: validated NASA C-MAPSS RUL, anomaly and health models."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from config.settings import HEALTH_THRESHOLDS
from dashboard.theme import PALETTE, SERIES_COLORS
from dashboard.widgets.common import (
    BasePage,
    Card,
    DataTable,
    KpiCard,
    ProvenanceTag,
    StatusChip,
    combo_box,
    fit_combo,
    form_label,
    make_button,
)
from dashboard.widgets.plot_helpers import make_plot, plot_curve
from ml.model_manager import sensor_symbols
from ml.predict import predict_engine

HEALTH_COLORS = {"NORMAL": PALETTE["green"], "WARNING": PALETTE["orange"], "CRITICAL": PALETTE["red"]}
MODEL_TYPE_LABELS = {"rf": "Random Forest Regressor", "xgb": "XGBoost Regressor"}
MODEL_TYPE_SHORT = {"rf": "Random Forest", "xgb": "XGBoost"}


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


class PredictiveMaintenancePage(BasePage):
    def __init__(self, state, parent=None):
        super().__init__(
            "AI Predictive Maintenance",
            "Remaining useful life (RUL), Isolation Forest anomaly detection and rule-based health assessment. Models are trained and validated only on NASA C-MAPSS; custom uploads and the digital twin never use them.",
            parent,
        )
        self.state = state
        self._fleet: pd.DataFrame | None = None
        self._engine_pred = None
        self._static_signature: tuple | None = None

        self.status_chip = StatusChip("NOT AVAILABLE")
        self.add_header_widget(self.status_chip)

        # ---- status banner ---------------------------------------------------
        self.banner = Card("Model applicability for the active dataset")
        banner_row = QHBoxLayout()
        banner_row.setSpacing(8)
        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("font-weight: 600;")
        self.model_combo = combo_box([])
        self.model_combo.setMinimumWidth(230)
        self.run_btn = make_button("Run prediction", "primary", slot=lambda: self.run_prediction(force=True))
        banner_row.addWidget(self.status_label, 1)
        banner_row.addWidget(form_label("Model"))
        banner_row.addWidget(self.model_combo)
        banner_row.addWidget(self.run_btn)
        self.banner.add_layout(banner_row)
        self.banner_note = QLabel(
            "The selected model per subset is the one with the lowest validation RMSE on a held-out 20 % of engines. "
            "Final models are refitted on all training engines; official test metrics use the last recorded cycle of each test engine "
            "and the official NASA RUL file. All numbers below come from actual training runs stored in data/models/model_registry.json."
        )
        self.banner_note.setObjectName("muted")
        self.banner_note.setWordWrap(True)
        self.banner.add(self.banner_note)
        self.add(self.banner)

        # ---- KPI row ---------------------------------------------------------
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self.kpi_model = KpiCard("MODEL", "NOT AVAILABLE", "no NASA dataset loaded", color=PALETTE["muted"], provenance="AI-PREDICTED")
        self.kpi_rmse = KpiCard("TEST RMSE", "NOT AVAILABLE", "cycles (last cycle per engine)", color=PALETTE["green"])
        self.kpi_mae_r2 = KpiCard("TEST MAE / R²", "NOT AVAILABLE", "MAE [cycles] / coefficient of determination", color=PALETTE["green"])
        self.kpi_nasa = KpiCard("NASA SCORE", "NOT AVAILABLE", "asymmetric scoring function", color=PALETTE["green"])
        self.kpi_fleet = KpiCard("FLEET", "NOT AVAILABLE", "official test engines predicted", color=PALETTE["blue"], provenance="AI-PREDICTED")
        for card in (self.kpi_model, self.kpi_rmse, self.kpi_mae_r2, self.kpi_nasa, self.kpi_fleet):
            kpi_row.addWidget(card, 1)
        self.add_layout(kpi_row)

        # ---- fleet predictions ----------------------------------------------
        self.fleet_card = Card("Fleet predictions at last recorded cycle")
        self.fleet_prov = ProvenanceTag("AI-PREDICTED")
        self.fleet_card.add_header_widget(self.fleet_prov)
        self.fleet_note = QLabel("")
        self.fleet_note.setObjectName("muted")
        self.fleet_note.setWordWrap(True)
        self.fleet_card.add(self.fleet_note)
        self.fleet_table = DataTable(min_height=330, max_height=470)
        self.fleet_card.add(self.fleet_table)
        self.add(self.fleet_card)

        # ---- plots -----------------------------------------------------------
        row = QHBoxLayout()
        row.setSpacing(12)
        self.scatter_card = Card("Predicted vs official RUL", "Each point is one engine at its last recorded cycle; dashed line = perfect prediction.")
        self.scatter_plot = make_plot("", "Official RUL [cycles]", "Predicted RUL [cycles]", height=250, show_legend=False)
        self.scatter_card.add(self.scatter_plot)
        self.scatter_note = QLabel("")
        self.scatter_note.setObjectName("muted")
        self.scatter_note.setWordWrap(True)
        self.scatter_card.add(self.scatter_note)
        row.addWidget(self.scatter_card, 3)

        self.health_chart_card = Card("Health status distribution", "Rule-based health classification of the fleet at the last recorded cycle.")
        self.health_plot = make_plot("", "", "Engines", height=250, show_legend=False)
        self.health_chart_card.add(self.health_plot)
        self.health_note = QLabel("NORMAL: RUL ≥ 60 and anomaly below threshold · WARNING: RUL 20–60 or anomaly score > 1.20 · CRITICAL: RUL < 20 or anomaly score > 1.60.")
        self.health_note.setObjectName("muted")
        self.health_note.setWordWrap(True)
        self.health_chart_card.add(self.health_note)
        row.addWidget(self.health_chart_card, 2)
        self.add_layout(row)

        # ---- model metrics tables -------------------------------------------
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(12)
        self.model_card = Card("RUL model validation & official test metrics", "Measured from actual training runs (data/models/training_metrics.json).")
        self.model_table = DataTable(min_height=220, max_height=330)
        self.model_card.add(self.model_table)
        metrics_row.addWidget(self.model_card, 3)
        self.anomaly_card = Card("Anomaly detector & health classifier (official test set)")
        self.anomaly_table = DataTable(min_height=220, max_height=330)
        self.anomaly_card.add(self.anomaly_table)
        metrics_row.addWidget(self.anomaly_card, 2)
        self.add_layout(metrics_row)

        # ---- single-engine trajectory ---------------------------------------
        self.trajectory_card = Card("Engine trajectory — RUL & anomaly score vs cycle", "Per-cycle AI predictions for one engine of the active NASA dataset (AI-PREDICTED; anomaly score 1.0 = 98th percentile of healthy training rows).")
        traj_bar = QHBoxLayout()
        traj_bar.setSpacing(8)
        self.engine_combo = fit_combo(combo_box([]), 24)
        self.trajectory_btn = make_button("Plot trajectory", "secondary", slot=self.plot_trajectory)
        traj_bar.addWidget(form_label("Engine"))
        traj_bar.addWidget(self.engine_combo)
        traj_bar.addWidget(self.trajectory_btn)
        traj_bar.addStretch(1)
        self.trajectory_card.add_layout(traj_bar)
        traj_plots = QHBoxLayout()
        traj_plots.setSpacing(10)
        self.rul_plot = make_plot("RUL vs cycle", "Cycle", "RUL [cycles]", height=240)
        self.anomaly_plot = make_plot("Anomaly score vs cycle", "Cycle", "Anomaly score (1.0 = healthy threshold)", height=240)
        traj_plots.addWidget(self.rul_plot, 1)
        traj_plots.addWidget(self.anomaly_plot, 1)
        self.trajectory_card.add_layout(traj_plots)
        self.trajectory_note = QLabel("Select an engine and press 'Plot trajectory'.")
        self.trajectory_note.setObjectName("muted")
        self.trajectory_note.setWordWrap(True)
        self.trajectory_card.add(self.trajectory_note)
        self.add(self.trajectory_card)

        # ---- signals ---------------------------------------------------------
        self.model_combo.currentIndexChanged.connect(self._model_changed)
        self.state.dataset_changed.connect(self._on_dataset_changed)
        self.state.settings_changed.connect(lambda: None)

        self._populate_metrics_tables()
        self.refresh_from_state()

    # ------------------------------------------------------------- static info
    def _populate_metrics_tables(self) -> None:
        rows = self.state.models.summary_rows()
        self.model_table.set_data(
            rows,
            columns=[
                ("subset", "Subset"), ("model", "Model"), ("selected", "Selected"),
                ("val_rmse", "Val RMSE"), ("val_mae", "Val MAE"), ("val_r2", "Val R²"),
                ("test_rmse", "Test RMSE"), ("test_mae", "Test MAE"), ("test_r2", "Test R²"),
                ("test_nasa_score", "Test NASA score"), ("test_bias", "Test bias"),
            ],
            formatters={
                "selected": lambda v: "YES" if v else "",
                "val_rmse": lambda v: f"{v:.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "val_mae": lambda v: f"{v:.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "val_r2": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "test_rmse": lambda v: f"{v:.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "test_mae": lambda v: f"{v:.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "test_r2": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "test_nasa_score": lambda v: f"{v:,.1f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "test_bias": lambda v: f"{v:+.2f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
            },
            stretch_columns=["model"],
        )
        anomaly_rows = []
        for sid, entry in self.state.ml_payload.get("subsets", {}).items():
            an = entry.get("anomaly", {})
            ev = an.get("evaluation", {})
            he = entry.get("health", {}).get("evaluation", {})
            anomaly_rows.append(
                {
                    "subset": sid,
                    "healthy_rows": an.get("metadata", {}).get("n_healthy_rows"),
                    "early_fp": ev.get("early_false_positive_rate"),
                    "late_det": ev.get("late_detection_rate"),
                    "flagged30": ev.get("engines_flagged_last_30_cycles_fraction"),
                    "acc": he.get("accuracy"),
                    "f1": he.get("macro_f1"),
                    "rul_model": (entry.get("health", {}).get("rul_model") or "").upper() or "n/a",
                }
            )
        self.anomaly_table.set_data(
            anomaly_rows,
            columns=[
                ("subset", "Subset"), ("rul_model", "RUL model"), ("healthy_rows", "Healthy rows"),
                ("early_fp", "Early-life FP rate"), ("late_det", "Late detection rate (RUL≤30)"),
                ("flagged30", "Engines flagged in last 30 cycles"), ("acc", "Health accuracy"), ("f1", "Health macro-F1"),
            ],
            formatters={
                "healthy_rows": lambda v: f"{int(v):,}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "early_fp": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "late_det": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "flagged30": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "acc": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "f1": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
            },
            stretch_columns=["rul_model"],
        )
        if not anomaly_rows:
            self.anomaly_table.set_data([], columns=[("subset", "Subset"), ("note", "Status")])

    # ------------------------------------------------------------- state sync
    def _on_dataset_changed(self) -> None:
        self.refresh_from_state()

    def refresh_from_state(self, run: bool = False) -> None:
        ds = self.state.dataset
        status = self.state.rul_status()
        self.status_chip.set_status("AVAILABLE" if status.get("available") else "NOT AVAILABLE")
        self.status_label.setText(f"Active dataset: {(ds.name if ds else 'none')} — {status.get('message', '')}")
        self.status_label.setStyleSheet(f"font-weight: 600; color: {PALETTE['green'] if status.get('available') else PALETTE['red']};")

        # model selector
        previous_mt = self.model_combo.currentData()
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItem("Selected model (best validation RMSE)", None)
        subset_id = ds.subset_id if (ds is not None and status.get("available")) else None
        if subset_id and self.state.models.has_subset(subset_id):
            for mt in self.state.models.model_types(subset_id):
                self.model_combo.addItem(MODEL_TYPE_LABELS.get(mt, mt), mt)
        if previous_mt is not None:
            idx = self.model_combo.findData(previous_mt)
            if idx >= 0:
                self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)
        self.run_btn.setEnabled(bool(status.get("available")))
        self.model_combo.setEnabled(bool(status.get("available")))

        # registry KPIs
        if subset_id:
            entry = self.state.models.entry(subset_id) or {}
            mt = self.model_combo.currentData() or entry.get("best_model")
            payload = entry.get("models", {}).get(mt, {})
            test = payload.get("test", {})
            mt_key = mt or ""
            self.kpi_model.set_value(MODEL_TYPE_SHORT.get(mt_key, str(mt_key).upper() or "NOT AVAILABLE"), f"{subset_id} · selected by validation RMSE · refit on all training engines", color=PALETTE["green"])
            self.kpi_rmse.set_value(f"{test['rmse']:.2f}" if test.get("rmse") is not None else "NOT AVAILABLE", "cycles (last cycle per engine)")
            if test.get("mae") is not None and test.get("r2") is not None:
                self.kpi_mae_r2.set_value(f"{test['mae']:.2f} / {test['r2']:.3f}", "MAE [cycles] / R² (test set)")
            else:
                self.kpi_mae_r2.set_value("NOT AVAILABLE", "MAE [cycles] / R²")
            self.kpi_nasa.set_value(f"{test['nasa_score']:,.1f}" if test.get("nasa_score") is not None else "NOT AVAILABLE", "asymmetric scoring function")
        else:
            trained = self.state.models.trained_subsets()
            self.kpi_model.set_value("NOT AVAILABLE" if not trained else ", ".join(trained), "no validated model for the active dataset" if ds is not None else "no dataset loaded", color=PALETTE["muted"])
            for card in (self.kpi_rmse, self.kpi_mae_r2, self.kpi_nasa):
                card.set_value("NOT AVAILABLE", "requires a NASA C-MAPSS dataset")
            self.kpi_fleet.set_value("NOT AVAILABLE", "RUL disabled for this dataset", color=PALETTE["muted"])

        if not status.get("available"):
            self._clear_predictions(
                (ds.meta.get("split", "") if ds is not None else "none"),
            )
        if run and status.get("available"):
            self.run_prediction(force=False)

    def _clear_predictions(self, signature) -> None:
        self._static_signature = signature
        self._fleet = None
        self._engine_pred = None
        self.fleet_table.set_data([], columns=[])
        self.fleet_note.setText("RUL, anomaly and health predictions are NOT AVAILABLE for the active dataset.")
        self.engine_combo.clear()
        self.trajectory_btn.setEnabled(False)
        self.trajectory_note.setText("Engine trajectories require a NASA C-MAPSS dataset with a validated model.")
        for plot in (self.scatter_plot, self.health_plot, self.rul_plot, self.anomaly_plot):
            _reset_plot(plot)
        self.scatter_note.setText("NOT AVAILABLE — no validated NASA model applies to the active dataset.")
        self.kpi_fleet.set_value("NOT AVAILABLE", "RUL disabled for this dataset", color=PALETTE["muted"])

    def _model_changed(self) -> None:
        # update KPI tiles for the chosen model; prediction re-runs when the page is shown or Run is pressed
        self.refresh_from_state(run=False)
        if self.state.rul_status().get("available"):
            self.run_prediction(force=False)

    # ------------------------------------------------------------- prediction
    def run_prediction(self, force: bool = False) -> pd.DataFrame | None:
        ds = self.state.dataset
        status = self.state.rul_status()
        if ds is None or not status.get("available"):
            self._clear_predictions((ds.meta.get("split", "") if ds is not None else "none"))
            return None
        model_type = self.model_combo.currentData()
        frame = self.state.predictions(model_type=model_type, force=force)
        if frame is None:
            self._clear_predictions("failed")
            self.fleet_note.setText("Prediction failed — see the status bar for details.")
            return None
        self._fleet = frame
        self._static_signature = (ds.subset_id, ds.meta.get("split", ""), model_type)
        mt = frame.attrs.get("model_type") or model_type or status.get("model")
        self._show_fleet(frame, mt)
        self._populate_engine_combo(frame)
        self._draw_scatter(frame)
        self._draw_health_chart(frame)
        return frame

    def _refresh_kpis_for_model(self, mt: str) -> None:
        ds = self.state.dataset
        if ds is None or not ds.subset_id:
            return
        entry = self.state.models.entry(ds.subset_id) or {}
        payload = entry.get("models", {}).get(mt, {})
        test = payload.get("test", {})
        self.kpi_model.set_value(MODEL_TYPE_SHORT.get(mt, str(mt).upper() or "NOT AVAILABLE"), f"{ds.subset_id} · selected by validation RMSE · refit on all training engines", color=PALETTE["green"])
        self.kpi_rmse.set_value(f"{test['rmse']:.2f}" if test.get("rmse") is not None else "NOT AVAILABLE", "cycles (last cycle per engine)")
        if test.get("mae") is not None and test.get("r2") is not None:
            self.kpi_mae_r2.set_value(f"{test['mae']:.2f} / {test['r2']:.3f}", "MAE [cycles] / R² (test set)")
        else:
            self.kpi_mae_r2.set_value("NOT AVAILABLE", "MAE [cycles] / R²")
        self.kpi_nasa.set_value(f"{test['nasa_score']:,.1f}" if test.get("nasa_score") is not None else "NOT AVAILABLE", "asymmetric scoring function")

    def _show_fleet(self, frame: pd.DataFrame, model_type: str | None) -> None:
        ds = self.state.dataset
        self._refresh_kpis_for_model(model_type or "")
        n = len(frame)
        self.kpi_fleet.set_value(f"{n:,}", f"engines · {ds.meta.get('split', '') if ds else ''} split · {MODEL_TYPE_LABELS.get(model_type, str(model_type).upper())}", color=PALETTE["blue"])
        has_truth = "rul_true" in frame.columns and frame["rul_true"].notna().any()
        self.fleet_note.setText(
            f"{MODEL_TYPE_LABELS.get(model_type, str(model_type).upper())} model applied to '{ds.name}' ({n:,} engines, last recorded cycle). "
            + ("Predicted RUL is compared with the official NASA RUL; error = predicted - official." if has_truth else
               "This split has no independent RUL ground truth (training trajectories end at failure), so no error is reported.")
        )
        rows = []
        for _, r in frame.iterrows():
            rows.append(
                {
                    "engine": r["engine_id"],
                    "rul_pred": float(r["rul_pred"]),
                    "rul_true": float(r["rul_true"]) if pd.notna(r.get("rul_true")) else None,
                    "error": float(r["error"]) if pd.notna(r.get("error")) else None,
                    "anomaly_score": float(r["anomaly_score"]),
                    "anomaly_class": r["anomaly_class"],
                    "health": r["health_status"],
                    "affected": r.get("affected_sensors", "") if isinstance(r.get("affected_sensors", ""), str) else "",
                }
            )
        self.fleet_table.set_data(
            rows,
            columns=[
                ("engine", "Engine"), ("rul_pred", "RUL pred [cycles]"), ("rul_true", "Official RUL"),
                ("error", "Error"), ("anomaly_score", "Anomaly score"), ("anomaly_class", "Anomaly class"),
                ("health", "Health status"), ("affected", "Main deviating sensors"),
            ],
            formatters={
                "rul_pred": lambda v: f"{v:.1f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "rul_true": lambda v: f"{v:.0f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "error": lambda v: f"{v:+.1f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
                "anomaly_score": lambda v: f"{v:.3f}" if isinstance(v, (int, float)) else "NOT AVAILABLE",
            },
            stretch_columns=["affected"],
        )

    def _populate_engine_combo(self, frame: pd.DataFrame) -> None:
        current = self.engine_combo.currentData()
        self.engine_combo.blockSignals(True)
        self.engine_combo.clear()
        for _, r in frame.iterrows():
            self.engine_combo.addItem(f"Engine {r['engine_id']}  ·  predicted RUL {r['rul_pred']:.1f} cycles  ·  {r['health_status']}", r["engine_id"])
        idx = self.engine_combo.findData(current) if current is not None else -1
        if idx >= 0:
            self.engine_combo.setCurrentIndex(idx)
        self.engine_combo.blockSignals(False)
        self.trajectory_btn.setEnabled(self.engine_combo.count() > 0)
        self.trajectory_note.setText("Select an engine and press 'Plot trajectory' to see RUL and anomaly score over all cycles.")

    def _draw_scatter(self, frame: pd.DataFrame) -> None:
        _reset_plot(self.scatter_plot)
        item = self.scatter_plot.getPlotItem()
        sub = frame.dropna(subset=["rul_true", "rul_pred"]) if "rul_true" in frame.columns else frame.iloc[0:0]
        if sub.empty:
            self.scatter_note.setText("No official RUL available for this split — predicted vs official scatter is NOT AVAILABLE.")
            return
        lo = float(min(sub["rul_true"].min(), sub["rul_pred"].min()))
        hi = float(max(sub["rul_true"].max(), sub["rul_pred"].max()))
        pad = 0.05 * max(hi - lo, 1.0)
        self.scatter_plot.plot([lo - pad, hi + pad], [lo - pad, hi + pad], pen={"color": PALETTE["muted"], "width": 1.4, "style": Qt.PenStyle.DashLine})
        brushes = [pg.mkBrush(HEALTH_COLORS.get(str(s), PALETTE["muted"])) for s in sub["health_status"]]
        scatter = pg.ScatterPlotItem(
            x=sub["rul_true"].to_numpy(dtype=float), y=sub["rul_pred"].to_numpy(dtype=float),
            size=9, pen=pg.mkPen("#ffffff", width=1), brush=brushes,
        )
        item.addItem(scatter)
        item.setXRange(lo - pad, hi + pad, padding=0)
        item.setYRange(lo - pad, hi + pad, padding=0)
        rmse = float(np.sqrt(np.mean((sub["rul_pred"] - sub["rul_true"]) ** 2)))
        bias = float(np.mean(sub["rul_pred"] - sub["rul_true"]))
        self.scatter_note.setText(
            f"{len(sub)} engines with official RUL · RMSE {rmse:.2f} cycles · bias {bias:+.2f} cycles · points coloured by health status "
            "(green NORMAL, orange WARNING, red CRITICAL)."
        )

    def _draw_health_chart(self, frame: pd.DataFrame) -> None:
        _reset_plot(self.health_plot)
        item = self.health_plot.getPlotItem()
        order = ["NORMAL", "WARNING", "CRITICAL"]
        counts = [int((frame["health_status"] == k).sum()) for k in order]
        brushes = [pg.mkBrush(HEALTH_COLORS[k]) for k in order]
        item.addItem(pg.BarGraphItem(x=[0, 1, 2], height=counts, width=0.55, brushes=brushes, pen=pg.mkPen(None)))
        axis = item.getAxis("bottom")
        axis.setTicks([[(0, "NORMAL"), (1, "WARNING"), (2, "CRITICAL")]])
        item.setXRange(-0.6, 2.6, padding=0)
        top = max(max(counts), 1)
        item.setYRange(0, top * 1.18, padding=0)
        for x, c in zip((0, 1, 2), counts):
            text = pg.TextItem(str(c), color=PALETTE["text"], anchor=(0.5, 1.1))
            text.setPos(x, c)
            item.addItem(text)
        # keep tick labels after reset
        axis.setTicks([[(0, "NORMAL"), (1, "WARNING"), (2, "CRITICAL")]])
        self.health_plot.setLabel("left", "Engines", color="#54677e")

    # ------------------------------------------------------------- trajectory
    def plot_trajectory(self) -> None:
        ds = self.state.dataset
        if ds is None or not self.state.rul_status().get("available"):
            self.trajectory_note.setText("NOT AVAILABLE — trajectory requires a NASA C-MAPSS dataset with a validated model.")
            return
        engine_id = self.engine_combo.currentData()
        if engine_id is None:
            return
        model_type = self.model_combo.currentData()
        try:
            pred = predict_engine(ds, engine_id, self.state.models, model_type=model_type)
        except Exception as exc:  # noqa: BLE001
            self.trajectory_note.setText(f"Prediction failed: {exc}")
            return
        if not pred.available or pred.per_cycle.empty:
            self.trajectory_note.setText(pred.message or "Prediction NOT AVAILABLE for this engine.")
            return
        self._engine_pred = pred
        df = pred.per_cycle
        cycle = df["cycle"].to_numpy(dtype=float)
        _reset_plot(self.rul_plot)
        _reset_plot(self.anomaly_plot)
        self.rul_plot.getPlotItem().setTitle(f"Engine {engine_id} — RUL ({pred.model_label})", color=PALETTE["text"], size="10.5pt")
        plot_curve(self.rul_plot, cycle, df["rul_pred"].to_numpy(dtype=float), "Predicted RUL", SERIES_COLORS[0], width=2.4)
        if "rul_true" in df.columns and df["rul_true"].notna().any():
            truth = df[np.isfinite(df["rul_true"].to_numpy(dtype=float))]
            if not truth.empty:
                self.rul_plot.plot(truth["cycle"].to_numpy(dtype=float), truth["rul_true"].to_numpy(dtype=float),
                                   pen=None, symbol="o", symbolSize=8, symbolBrush=PALETTE["green"], symbolPen=PALETTE["card"], name="Official RUL")
        self.rul_plot.setLabel("bottom", "Cycle", color="#54677e")
        self.rul_plot.setLabel("left", "RUL [cycles]", color="#54677e")

        score = df["anomaly_score"].to_numpy(dtype=float)
        plot_curve(self.anomaly_plot, cycle, score, "Anomaly score", SERIES_COLORS[4], width=2.2)
        x_max = float(cycle.max()) if cycle.size else 1.0
        for level, color, text in ((1.0, PALETTE["orange"], "flag 1.0"), (1.6, PALETTE["red"], "critical 1.6")):
            self.anomaly_plot.plot([float(cycle.min()), x_max], [level, level], pen={"color": color, "width": 1.3, "style": Qt.PenStyle.DashLine})
        self.anomaly_plot.setLabel("bottom", "Cycle", color="#54677e")
        self.anomaly_plot.setLabel("left", "Anomaly score", color="#54677e")
        # flag positions
        flagged = df[df["anomaly_flag"].astype(bool)] if "anomaly_flag" in df.columns else df.iloc[0:0]
        if not flagged.empty:
            self.anomaly_plot.plot(flagged["cycle"].to_numpy(dtype=float), flagged["anomaly_score"].to_numpy(dtype=float),
                                   pen=None, symbol="t", symbolSize=7, symbolBrush=PALETTE["orange"], symbolPen=PALETTE["orange"])
        true_text = f" · official RUL at last cycle {pred.rul_true_last:.0f}" if pred.rul_true_last is not None else ""
        self.trajectory_note.setText(
            f"Engine {engine_id}: last cycle {pred.cycle_last} · predicted RUL {pred.rul_pred_last:.1f} cycles{true_text} · "
            f"anomaly score {pred.anomaly_score:.3f} ({pred.anomaly_class}) · health {pred.health.status} — {'; '.join(pred.health.reasons) or 'no rule triggered'} · "
            f"first anomaly flag in last 60 cycles: {pred.anomaly_cycle if pred.anomaly_cycle is not None else 'none'} · "
            f"main deviating sensors: {', '.join(pred.affected_sensors) or 'none'}."
        )

    def on_show(self) -> None:
        ds = self.state.dataset
        status = self.state.rul_status()
        signature = (ds.subset_id if ds is not None else None, ds.meta.get("split", "") if ds is not None else "", self.model_combo.currentData())
        if status.get("available"):
            self.refresh_from_state(run=False)
            if self._static_signature != signature or self._fleet is None:
                self.run_prediction(force=False)
        else:
            self.refresh_from_state(run=False)
