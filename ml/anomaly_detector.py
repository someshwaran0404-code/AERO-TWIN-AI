"""Unsupervised anomaly detection with Isolation Forest.

The detector is fitted on *real* NASA C-MAPSS healthy rows (early life,
RUL >= 100 cycles) of the training trajectories.  Anomaly score = raw
Isolation Forest score divided by the 98th percentile of the healthy training
scores, so a score above 1.0 means "more anomalous than 98 % of healthy data".
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from data_engine import nasa_loader

SYMBOL_BY_COLUMN = {s["column"]: s["symbol"] for s in nasa_loader.nasa_channel_specs()}
LABEL_BY_COLUMN = {s["column"]: s["label"] for s in nasa_loader.nasa_channel_specs()}


@dataclass
class AnomalyExplanation:
    sensor: str
    symbol: str
    z_score: float
    direction: str

    def as_text(self) -> str:
        arrow = "high" if self.direction == "high" else "low"
        return f"{self.symbol} ({self.sensor}) {arrow} ({self.z_score:+.2f} sigma)"


class AnomalyDetector:
    def __init__(
        self,
        sensor_columns: list[str] | None = None,
        seed: int = 42,
        n_estimators: int = 200,
        healthy_rul_min: float = 100.0,
        threshold_quantile: float = 0.98,
    ):
        self.sensor_columns = list(sensor_columns or nasa_loader.informative_sensors())
        self.seed = int(seed)
        self.n_estimators = int(n_estimators)
        self.healthy_rul_min = float(healthy_rul_min)
        self.threshold_quantile = float(threshold_quantile)
        self.scaler: StandardScaler | None = None
        self.iso: IsolationForest | None = None
        self.threshold_raw: float = 1.0
        self.healthy_raw_median: float = 0.0
        self.healthy_raw_p95: float = 0.0
        self.n_healthy_rows: int = 0

    # ------------------------------------------------------------------ fitting
    def fit(self, df: pd.DataFrame, rul_column: str = "rul") -> "AnomalyDetector":
        missing = [c for c in self.sensor_columns if c not in df.columns]
        if missing:
            raise KeyError(f"anomaly sensor columns missing: {missing}")
        values = df[self.sensor_columns].apply(pd.to_numeric, errors="coerce")
        if rul_column in df.columns:
            mask = (df[rul_column] >= self.healthy_rul_min) & values.notna().all(axis=1)
            if int(mask.sum()) < 50:
                mask = values.notna().all(axis=1)
        else:
            mask = values.notna().all(axis=1)
        healthy = values[mask].to_numpy(dtype=float)
        if healthy.shape[0] < 20:
            raise ValueError("not enough healthy rows to fit the anomaly detector")
        self.scaler = StandardScaler().fit(healthy)
        scaled = self.scaler.transform(healthy)
        self.iso = IsolationForest(
            n_estimators=self.n_estimators,
            contamination="auto",
            random_state=self.seed,
            n_jobs=-1,
        ).fit(scaled)
        raw = -self.iso.score_samples(scaled)
        self.healthy_raw_median = float(np.median(raw))
        self.healthy_raw_p95 = float(np.quantile(raw, 0.95))
        self.threshold_raw = float(max(np.quantile(raw, self.threshold_quantile), 1e-9))
        self.n_healthy_rows = int(healthy.shape[0])
        return self

    def _check(self) -> None:
        if self.scaler is None or self.iso is None:
            raise RuntimeError("AnomalyDetector is not fitted")

    def raw_scores(self, X: pd.DataFrame | np.ndarray) -> np.ndarray:
        self._check()
        frame = X[self.sensor_columns] if isinstance(X, pd.DataFrame) else X
        arr = np.asarray(frame, dtype=float)
        if not np.all(np.isfinite(arr)):
            arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        scaled = self.scaler.transform(arr)
        return -self.iso.score_samples(scaled)

    def score(self, X: pd.DataFrame | np.ndarray) -> np.ndarray:
        """Normalised anomaly score: > 1.0 means more anomalous than 98 % of healthy rows."""
        return self.raw_scores(X) / self.threshold_raw

    def predict(self, df: pd.DataFrame) -> pd.DataFrame:
        """Return a frame with anomaly_score, anomaly_flag and anomaly_class."""
        scores = self.score(df)
        out = pd.DataFrame(index=df.index)
        out["anomaly_score"] = scores
        out["anomaly_flag"] = scores > 1.0
        out["anomaly_class"] = np.where(scores > 1.2, "SEVERE_DEVIATION",
                                        np.where(scores > 1.0, "ABNORMAL_PATTERN", "NOMINAL"))
        return out

    # -------------------------------------------------------------- explanation
    def sensor_deviations(self, row: pd.Series | dict[str, float] | np.ndarray) -> list[AnomalyExplanation]:
        """Per-sensor standardised deviation from the healthy reference."""
        self._check()
        if isinstance(row, pd.Series):
            values = np.array([float(row[c]) for c in self.sensor_columns])
        elif isinstance(row, dict):
            values = np.array([float(row[c]) for c in self.sensor_columns])
        else:
            values = np.asarray(row, dtype=float)
        z = (values - self.scaler.mean_) / np.where(self.scaler.scale_ == 0, 1.0, self.scaler.scale_)
        order = np.argsort(-np.abs(z))
        result: list[AnomalyExplanation] = []
        for idx in order:
            if abs(z[idx]) < 0.25:
                break
            column = self.sensor_columns[idx]
            result.append(
                AnomalyExplanation(
                    sensor=column,
                    symbol=SYMBOL_BY_COLUMN.get(column, column),
                    z_score=float(z[idx]),
                    direction="high" if z[idx] > 0 else "low",
                )
            )
        return result

    def top_affected_sensors(self, row: pd.Series | dict[str, float] | np.ndarray, top_n: int = 4) -> list[AnomalyExplanation]:
        return self.sensor_deviations(row)[:top_n]

    def explain(self, row: pd.Series | dict[str, float] | np.ndarray, top_n: int = 4) -> dict[str, Any]:
        """Anomaly classification + affected sensors for one measurement snapshot."""
        score_value = float(self.score(np.asarray(
            [float(row[c]) for c in self.sensor_columns] if isinstance(row, (pd.Series, dict)) else row,
            dtype=float,
        ).reshape(1, -1))[0])
        affected = self.top_affected_sensors(row, top_n=top_n)
        if score_value > 1.2:
            classification = "SEVERE_DEVIATION"
        elif score_value > 1.0:
            classification = "ABNORMAL_PATTERN"
        else:
            classification = "NOMINAL"
        return {
            "anomaly_score": score_value,
            "anomaly_flag": bool(score_value > 1.0),
            "anomaly_class": classification,
            "affected_sensors": [a.as_text() for a in affected],
            "affected_sensor_details": [a.__dict__ for a in affected],
        }

    # ---------------------------------------------------------------- persistence
    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.__dict__, path, compress=3)
        return path

    @classmethod
    def load(cls, path: str | Path) -> "AnomalyDetector":
        payload = joblib.load(Path(path))
        detector = cls(sensor_columns=payload["sensor_columns"])
        detector.__dict__.update(payload)
        detector._check()
        return detector

    def metadata(self) -> dict[str, Any]:
        return {
            "sensor_columns": list(self.sensor_columns),
            "n_estimators": self.n_estimators,
            "healthy_rul_min": self.healthy_rul_min,
            "threshold_quantile": self.threshold_quantile,
            "threshold_raw": self.threshold_raw,
            "healthy_raw_median": self.healthy_raw_median,
            "healthy_raw_p95": self.healthy_raw_p95,
            "n_healthy_rows": self.n_healthy_rows,
        }
