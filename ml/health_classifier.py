"""Transparent, rule-based engine health classification.

Classes: NORMAL, WARNING, CRITICAL, NOT AVAILABLE.

Rules (documented in docs/AI_METHODOLOGY.md, thresholds in config/settings.py):
  * RUL component (only when a validated RUL prediction exists):
        RUL < 20 cycles            -> CRITICAL
        20 <= RUL < 60 cycles      -> WARNING
        RUL >= 60 cycles           -> NORMAL
  * Anomaly component (only when a validated anomaly score exists):
        score >= 1.60              -> CRITICAL
        score >= 1.20              -> WARNING
        otherwise                  -> NORMAL
    (an anomaly flag at score > 1.0 is reported by the anomaly detector, but an
    advisory-level deviation 1.0-1.2 does not by itself change the health class)
  * Combined status = most severe component.

The classifier is rule based on purpose: there is no hidden model and every
decision can be traced back to a threshold.  Its accuracy against held-out
NASA ground truth is measured (not assumed) by the training pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from config.settings import HEALTH_THRESHOLDS

STATUS_ORDER = {"NOT AVAILABLE": -1, "NORMAL": 0, "WARNING": 1, "CRITICAL": 2}


@dataclass(frozen=True)
class HealthAssessment:
    status: str
    rul_component: str | None = None
    anomaly_component: str | None = None
    reasons: tuple[str, ...] = field(default_factory=tuple)
    rul: float | None = None
    anomaly_score: float | None = None

    @property
    def available(self) -> bool:
        return self.status != "NOT AVAILABLE"


def rul_status(rul: float | None, thresholds: dict[str, float] | None = None) -> str | None:
    if rul is None or not np.isfinite(rul):
        return None
    t = thresholds or HEALTH_THRESHOLDS
    if rul < t["rul_warning_min"]:
        return "CRITICAL"
    if rul < t["rul_normal_min"]:
        return "WARNING"
    return "NORMAL"


def anomaly_status(score: float | None, thresholds: dict[str, float] | None = None) -> str | None:
    if score is None or not np.isfinite(score):
        return None
    t = thresholds or HEALTH_THRESHOLDS
    if score >= t["anomaly_critical_score"]:
        return "CRITICAL"
    if score >= t["anomaly_warning_score"]:
        return "WARNING"
    return "NORMAL"


class HealthClassifier:
    """Combines RUL and anomaly evidence into a health status with reasons."""

    def __init__(self, thresholds: dict[str, float] | None = None):
        self.thresholds = dict(thresholds or HEALTH_THRESHOLDS)

    def classify(
        self,
        rul: float | None = None,
        anomaly_score: float | None = None,
        anomaly_flag: bool | None = None,
    ) -> HealthAssessment:
        reasons: list[str] = []
        rul_comp = rul_status(rul, self.thresholds)
        if rul_comp is not None:
            reasons.append(
                f"Predicted RUL {rul:.1f} cycles -> {rul_comp} "
                f"(thresholds: <{self.thresholds['rul_warning_min']:.0f} CRITICAL, "
                f"<{self.thresholds['rul_normal_min']:.0f} WARNING)"
            )
        anomaly_comp = anomaly_status(anomaly_score, self.thresholds)
        if anomaly_comp is None and anomaly_flag:
            anomaly_comp = "WARNING"
        if anomaly_comp is not None:
            prefix = "Anomaly flag raised" if anomaly_flag else "No anomaly flagged"
            reasons.append(
                f"{prefix}; anomaly score {anomaly_score:.2f} -> {anomaly_comp} "
                f"(WARNING >= {self.thresholds['anomaly_warning_score']:.2f}, "
                f"CRITICAL >= {self.thresholds['anomaly_critical_score']:.2f})"
            )
        components = [c for c in (rul_comp, anomaly_comp) if c is not None]
        if not components:
            return HealthAssessment(status="NOT AVAILABLE", reasons=("No validated RUL prediction or anomaly score is available.",))
        status = max(components, key=lambda c: STATUS_ORDER[c])
        return HealthAssessment(
            status=status,
            rul_component=rul_comp,
            anomaly_component=anomaly_comp,
            reasons=tuple(reasons),
            rul=rul,
            anomaly_score=anomaly_score,
        )

    def truth_status(self, rul_true: float) -> str:
        return rul_status(rul_true, self.thresholds) or "NOT AVAILABLE"

    def evaluate(
        self,
        rul_true,
        rul_pred,
        anomaly_scores=None,
        anomaly_flags=None,
    ) -> dict[str, Any]:
        """Compare predicted health classes with classes derived from true RUL."""
        rul_true = np.asarray(rul_true, dtype=float)
        rul_pred = np.asarray(rul_pred, dtype=float)
        n = rul_true.size
        y_true: list[str] = []
        y_pred: list[str] = []
        for i in range(n):
            score = None if anomaly_scores is None else float(np.asarray(anomaly_scores)[i])
            flag = None if anomaly_flags is None else bool(np.asarray(anomaly_flags)[i])
            y_true.append(self.truth_status(float(rul_true[i])))
            y_pred.append(self.classify(float(rul_pred[i]), score, flag).status)
        labels = ["NORMAL", "WARNING", "CRITICAL"]
        matrix = {t: {p: 0 for p in labels} for t in labels}
        for t, p in zip(y_true, y_pred):
            matrix[t][p] = matrix[t].get(p, 0) + 1
        correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
        per_class: dict[str, dict[str, float]] = {}
        for label in labels:
            tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
            fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
            fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
            precision = tp / (tp + fp) if (tp + fp) else 0.0
            recall = tp / (tp + fn) if (tp + fn) else 0.0
            f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
            per_class[label] = {
                "precision": precision, "recall": recall, "f1": f1,
                "support": int(sum(1 for t in y_true if t == label)),
            }
        f1_macro = float(np.mean([per_class[l]["f1"] for l in labels]))
        return {
            "n": int(n),
            "accuracy": float(correct / n) if n else None,
            "macro_f1": f1_macro,
            "confusion_matrix": matrix,
            "per_class": per_class,
            "predicted_distribution": {l: int(y_pred.count(l)) for l in labels},
            "true_distribution": {l: int(y_true.count(l)) for l in labels},
            "rules": {
                "rul_warning_below": self.thresholds["rul_warning_min"],
                "rul_normal_min": self.thresholds["rul_normal_min"],
                "anomaly_warning_score": self.thresholds["anomaly_warning_score"],
                "anomaly_critical_score": self.thresholds["anomaly_critical_score"],
            },
        }


def classify_dataframe(
    frame: pd.DataFrame,
    rul_column: str | None = "rul_pred",
    anomaly_column: str | None = "anomaly_score",
    classifier: HealthClassifier | None = None,
) -> pd.DataFrame:
    """Row-wise health classification for a dataset with RUL/anomaly columns."""
    classifier = classifier or HealthClassifier()
    out = frame.copy()
    statuses: list[str] = []
    reasons: list[str] = []
    for _, row in frame.iterrows():
        rul = float(row[rul_column]) if rul_column and rul_column in frame.columns and pd.notna(row[rul_column]) else None
        score = float(row[anomaly_column]) if anomaly_column and anomaly_column in frame.columns and pd.notna(row[anomaly_column]) else None
        assessment = classifier.classify(rul=rul, anomaly_score=score)
        statuses.append(assessment.status)
        reasons.append("; ".join(assessment.reasons))
    out["health_status"] = statuses
    out["health_reasons"] = reasons
    return out
