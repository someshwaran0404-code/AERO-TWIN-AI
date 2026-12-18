"""Evaluation utilities for RUL regression, anomaly detection and health classes."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ml.anomaly_detector import AnomalyDetector
from ml.feature_engineering import FeatureConfig, feature_frame_sorted
from ml.health_classifier import HealthClassifier
from ml.rul_model import RULModel, regression_metrics


def evaluate_test_predictions(
    model: RULModel, test_df: pd.DataFrame, feature_config: FeatureConfig
) -> dict[str, Any]:
    """Predict a NASA test split and compute metrics.

    ``metrics_last`` uses only the final recorded cycle of each test engine
    (the official C-MAPSS benchmark convention).  ``metrics_all`` uses every
    cycle and is reported for completeness.
    """
    work, features = feature_frame_sorted(test_df, feature_config)
    pred = model.predict(features)
    out = work[["engine_id", "cycle"]].copy()
    out["rul_true"] = work["rul"].to_numpy(dtype=float)
    out["rul_pred"] = pred
    out["error"] = out["rul_pred"] - out["rul_true"]
    last = out.groupby("engine_id", sort=False).tail(1).reset_index(drop=True)
    return {
        "per_engine": last,
        "per_cycle": out,
        "metrics_last": regression_metrics(last["rul_true"], last["rul_pred"]),
        "metrics_all": regression_metrics(out["rul_true"], out["rul_pred"]),
    }


def evaluate_anomaly_detector(detector: AnomalyDetector, test_df: pd.DataFrame) -> dict[str, Any]:
    """Quantify anomaly detection on a labelled NASA test split.

    * early-life false-positive rate: flagged share of rows with true RUL > 100
    * late-life detection rate: flagged share of rows with true RUL <= 30
    * fraction of engines flagged at least once in their last 30 cycles
    * lead time: cycles between the first flagged cycle in the last 60 cycles and the end
    """
    if "rul" not in test_df.columns:
        raise ValueError("anomaly evaluation requires true RUL labels")
    predictions = detector.predict(test_df)
    frame = test_df[["engine_id", "cycle", "rul"]].copy()
    frame["anomaly_score"] = predictions["anomaly_score"].to_numpy()
    frame["anomaly_flag"] = predictions["anomaly_flag"].to_numpy()
    frame["anomaly_class"] = predictions["anomaly_class"].to_numpy()

    early = frame[frame["rul"] > 100]
    late = frame[frame["rul"] <= 30]
    early_rows = int(len(early))
    late_rows = int(len(late))
    engines_total = int(frame["engine_id"].nunique())
    flagged_last30 = 0
    lead_cycles: list[float] = []
    for _, group in frame.groupby("engine_id", sort=False):
        group = group.sort_values("cycle")
        tail = group.tail(30)
        if bool(tail["anomaly_flag"].any()):
            flagged_last30 += 1
        window = group[group["rul"] <= 60]
        hits = window[window["anomaly_flag"]]
        if not hits.empty:
            first = hits.iloc[0]
            lead_cycles.append(float(first["rul"]))
    return {
        "n_rows": int(len(frame)),
        "n_engines": engines_total,
        "threshold_raw": detector.threshold_raw,
        "early_false_positive_rate": float(early["anomaly_flag"].mean()) if early_rows else None,
        "late_detection_rate": float(late["anomaly_flag"].mean()) if late_rows else None,
        "engines_flagged_last_30_cycles_fraction": float(flagged_last30 / engines_total) if engines_total else None,
        "mean_lead_cycles_when_detected": float(np.mean(lead_cycles)) if lead_cycles else None,
        "engines_detected_within_last_60_cycles": int(len(lead_cycles)),
        "early_rows": early_rows,
        "late_rows": late_rows,
    }


def evaluate_health_classifier(
    classifier: HealthClassifier,
    per_engine: pd.DataFrame,
    anomaly_frame: pd.DataFrame | None,
    rul_true_col: str = "rul_true",
    rul_pred_col: str = "rul_pred",
) -> dict[str, Any]:
    """Evaluate rule-based health classes against classes derived from true RUL."""
    merged = per_engine.copy()
    if anomaly_frame is not None:
        merged = merged.merge(
            anomaly_frame[["engine_id", "anomaly_score", "anomaly_flag"]],
            on="engine_id",
            how="left",
        )
    else:
        merged["anomaly_score"] = np.nan
        merged["anomaly_flag"] = False
    return classifier.evaluate(
        merged[rul_true_col].to_numpy(dtype=float),
        merged[rul_pred_col].to_numpy(dtype=float),
        merged["anomaly_score"].to_numpy(dtype=float),
        merged["anomaly_flag"].to_numpy(dtype=bool),
    )


def per_engine_anomaly_summary(detector: AnomalyDetector, test_df: pd.DataFrame) -> pd.DataFrame:
    """One row per engine: last-cycle anomaly score/flag and last-cycle sensor deviations."""
    predictions = detector.predict(test_df)
    frame = test_df[["engine_id", "cycle"]].copy()
    frame["anomaly_score"] = predictions["anomaly_score"].to_numpy()
    frame["anomaly_flag"] = predictions["anomaly_flag"].to_numpy()
    last = frame.groupby("engine_id", sort=False).tail(1).reset_index(drop=True)
    return last
