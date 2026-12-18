"""Remaining Useful Life (RUL) regression models and evaluation metrics.

Two model families are supported: Random Forest and XGBoost (gradient boosted
trees).  Both are trained on NASA C-MAPSS engine trajectories with the
engine-level split performed by the training pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
def nasa_score(y_true, y_pred) -> float:
    """Asymmetric PHM08 scoring function (lower is better).

    s = sum( exp(-d/13) - 1 ) for d < 0  (early prediction)
        sum( exp( d/10) - 1 ) for d >= 0 (late prediction),  d = y_pred - y_true
    Late predictions are penalised more strongly than early ones.
    """
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    d = y_pred - y_true
    return float(np.sum(np.where(d < 0, np.exp(-d / 13.0) - 1.0, np.exp(d / 10.0) - 1.0)))


def regression_metrics(y_true, y_pred) -> dict[str, Any]:
    """RMSE, MAE, R2, bias and the NASA asymmetric score."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if y_true.size == 0:
        return {"n": 0, "rmse": None, "mae": None, "r2": None, "nasa_score": None, "bias": None}
    error = y_pred - y_true
    rmse = float(np.sqrt(np.mean(error ** 2)))
    mae = float(np.mean(np.abs(error)))
    ss_res = float(np.sum(error ** 2))
    ss_tot = float(np.sum((y_true - y_true.mean()) ** 2))
    r2 = float(1.0 - ss_res / ss_tot) if ss_tot > 0 else None
    return {
        "n": int(y_true.size),
        "rmse": rmse,
        "mae": mae,
        "r2": r2,
        "nasa_score": nasa_score(y_true, y_pred),
        "bias": float(np.mean(y_pred - y_true)),
    }


# ---------------------------------------------------------------------------
# Model wrapper
# ---------------------------------------------------------------------------
SUPPORTED_MODELS = ("rf", "xgb")
MODEL_LABELS = {"rf": "Random Forest Regressor", "xgb": "XGBoost Regressor"}


def make_regressor(model_type: str, seed: int = 42):
    if model_type == "rf":
        from sklearn.ensemble import RandomForestRegressor

        return RandomForestRegressor(
            n_estimators=200,
            max_depth=None,
            min_samples_leaf=3,
            max_features=0.6,
            n_jobs=-1,
            random_state=seed,
        )
    if model_type == "xgb":
        from xgboost import XGBRegressor

        return XGBRegressor(
            n_estimators=400,
            max_depth=6,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            min_child_weight=4,
            reg_lambda=1.0,
            tree_method="hist",
            random_state=seed,
            n_jobs=4,
            verbosity=0,
        )
    raise ValueError(f"unsupported model type '{model_type}' (expected one of {SUPPORTED_MODELS})")


@dataclass
class RULModel:
    """A fitted RUL regressor with its feature list and target cap metadata."""

    model_type: str
    feature_names: list[str]
    target_cap: float
    estimator: Any = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def label(self) -> str:
        return MODEL_LABELS.get(self.model_type, self.model_type)

    def fit(self, X: pd.DataFrame | np.ndarray, y) -> "RULModel":
        x_arr = self._as_matrix(X)
        self.estimator = make_regressor(self.model_type, seed=int(self.metadata.get("seed", 42)))
        self.estimator.fit(x_arr, np.asarray(y, dtype=float))
        return self

    def _as_matrix(self, X: pd.DataFrame | np.ndarray) -> np.ndarray:
        if isinstance(X, pd.DataFrame):
            missing = [c for c in self.feature_names if c not in X.columns]
            if missing:
                raise KeyError(f"features missing for RUL prediction: {missing[:5]} ...")
            X = X[self.feature_names]
        arr = np.asarray(X, dtype=float)
        if not np.all(np.isfinite(arr)):
            arr = np.nan_to_num(arr, nan=0.0, posinf=0.0, neginf=0.0)
        return arr

    def predict(self, X: pd.DataFrame | np.ndarray) -> np.ndarray:
        if self.estimator is None:
            raise RuntimeError("RULModel is not fitted")
        pred = self.estimator.predict(self._as_matrix(X))
        return np.clip(pred, 0.0, self.target_cap)

    def feature_importances(self) -> pd.Series:
        if self.estimator is None or not hasattr(self.estimator, "feature_importances_"):
            return pd.Series(dtype=float)
        values = np.asarray(self.estimator.feature_importances_, dtype=float)
        series = pd.Series(values, index=self.feature_names).sort_values(ascending=False)
        return series

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(
            {
                "model_type": self.model_type,
                "feature_names": list(self.feature_names),
                "target_cap": float(self.target_cap),
                "estimator": self.estimator,
                "metadata": self.metadata,
            },
            path,
            compress=3,
        )
        return path

    @classmethod
    def load(cls, path: str | Path) -> "RULModel":
        payload = joblib.load(Path(path))
        model = cls(
            model_type=payload["model_type"],
            feature_names=list(payload["feature_names"]),
            target_cap=float(payload["target_cap"]),
            estimator=payload["estimator"],
            metadata=dict(payload.get("metadata", {})),
        )
        if model.estimator is None:
            raise RuntimeError(f"model file {path} does not contain a fitted estimator")
        return model


def summarize_importance(model: RULModel, top_n: int = 15) -> list[dict[str, Any]]:
    importance = model.feature_importances().head(top_n)
    total = float(model.feature_importances().sum()) or 1.0
    return [
        {"feature": name, "importance": float(value), "share_pct": float(value / total * 100.0)}
        for name, value in importance.items()
    ]
