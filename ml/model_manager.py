"""Model registry: loading, caching and compatibility checks for trained models."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from config.settings import (
    METRICS_PATH,
    MODELS_DIR,
    MODEL_REGISTRY_PATH,
    NASA_SUBSETS,
    RUL_CAP,
    DatasetKind,
    load_json,
    load_sensor_config,
    save_json,
)
from data_engine.dataset_loader import LoadedDataset
from ml.feature_engineering import DEFAULT_FEATURE_SENSORS, FeatureConfig
from ml.rul_model import RULModel

CUSTOM_RUL_UNAVAILABLE_MESSAGE = (
    "RUL prediction is NOT AVAILABLE for this dataset. The RUL models were trained on "
    "NASA C-MAPSS sensor channels (deg R, psia, rpm, pps/psi, lbm/s) and applying them to "
    "an unrelated dataset without a validated feature mapping and model would be invalid. "
    "Load a NASA C-MAPSS subset to use RUL prediction."
)


class ModelManager:
    """Single entry point for model metadata and model instances."""

    def __init__(self, registry_path: Path | None = None, models_dir: Path | None = None):
        self.registry_path = Path(registry_path or MODEL_REGISTRY_PATH)
        self.models_dir = Path(models_dir or MODELS_DIR)
        self.registry: dict[str, Any] = {"subsets": {}, "updated_at": None}
        self._rul_cache: dict[tuple[str, str], RULModel] = {}
        self._anomaly_cache: dict[str, Any] = {}
        self.reload()

    def reload(self) -> None:
        self._rul_cache.clear()
        self._anomaly_cache.clear()
        if self.registry_path.exists():
            try:
                self.registry = load_json(self.registry_path)
            except Exception:  # noqa: BLE001
                self.registry = {"subsets": {}, "updated_at": None}
        else:
            self.registry = {"subsets": {}, "updated_at": None}
        self.registry.setdefault("subsets", {})

    # ------------------------------------------------------------- inspection
    def trained_subsets(self) -> list[str]:
        return [s for s in NASA_SUBSETS if s in self.registry["subsets"]]

    def entry(self, subset_id: str) -> dict[str, Any] | None:
        return self.registry["subsets"].get(subset_id)

    def has_subset(self, subset_id: str) -> bool:
        return subset_id in self.registry["subsets"]

    def best_model_name(self, subset_id: str) -> str | None:
        entry = self.entry(subset_id)
        return entry.get("best_model") if entry else None

    def model_types(self, subset_id: str) -> list[str]:
        entry = self.entry(subset_id)
        return list(entry.get("models", {}).keys()) if entry else []

    def model_path(self, subset_id: str, model_type: str) -> Path:
        entry = self.entry(subset_id)
        if not entry or model_type not in entry.get("models", {}):
            raise KeyError(f"no trained '{model_type}' model for {subset_id}")
        return self.models_dir / entry["models"][model_type]["model_path"]

    def anomaly_path(self, subset_id: str) -> Path:
        entry = self.entry(subset_id)
        if not entry or "anomaly" not in entry:
            raise KeyError(f"no anomaly detector for {subset_id}")
        return self.models_dir / entry["anomaly"]["model_path"]

    def feature_config(self, subset_id: str) -> FeatureConfig:
        entry = self.entry(subset_id)
        if entry is None:
            return FeatureConfig()
        raw = entry.get("feature_config", {})
        return FeatureConfig(
            sensor_columns=tuple(raw.get("sensor_columns", DEFAULT_FEATURE_SENSORS)),
            settings_columns=tuple(raw.get("settings_columns", ("setting_1", "setting_2", "setting_3"))),
            window=int(raw.get("window", 5)),
            delta_lag=int(raw.get("delta_lag", 10)),
        )

    def target_cap(self, subset_id: str) -> float:
        entry = self.entry(subset_id)
        return float(entry.get("target_cap", RUL_CAP)) if entry else float(RUL_CAP)

    # ---------------------------------------------------------------- loading
    def load_rul_model(self, subset_id: str, model_type: str | None = None) -> RULModel:
        model_type = model_type or self.best_model_name(subset_id)
        if model_type is None:
            raise KeyError(f"no trained RUL model registered for {subset_id}")
        key = (subset_id, model_type)
        if key not in self._rul_cache:
            self._rul_cache[key] = RULModel.load(self.model_path(subset_id, model_type))
        return self._rul_cache[key]

    def load_anomaly_detector(self, subset_id: str):
        from ml.anomaly_detector import AnomalyDetector

        if subset_id not in self._anomaly_cache:
            self._anomaly_cache[subset_id] = AnomalyDetector.load(self.anomaly_path(subset_id))
        return self._anomaly_cache[subset_id]

    # ---------------------------------------------------------- compatibility
    def rul_model_status(self, dataset: LoadedDataset | None) -> dict[str, Any]:
        """Whether a validated RUL model may be applied to ``dataset``."""
        if dataset is None:
            return {"available": False, "message": "No dataset loaded.", "subset_id": None, "model": None}
        if dataset.kind == DatasetKind.NASA_CMAPSS and dataset.subset_id:
            entry = self.entry(dataset.subset_id)
            if entry is None:
                return {
                    "available": False,
                    "subset_id": dataset.subset_id,
                    "model": None,
                    "message": (
                        f"No trained model is registered for {dataset.subset_id}. "
                        "Run `python -m ml.train` to train and validate it on this subset."
                    ),
                }
            return {
                "available": True,
                "subset_id": dataset.subset_id,
                "model": entry.get("best_model"),
                "message": (
                    f"Validated {entry.get('best_model', '').upper()} model for {dataset.subset_id} "
                    "(NASA C-MAPSS channels, same units and feature mapping)."
                ),
            }
        return {"available": False, "subset_id": None, "model": None, "message": CUSTOM_RUL_UNAVAILABLE_MESSAGE}

    def anomaly_status(self, dataset: LoadedDataset | None) -> dict[str, Any]:
        rul_status = self.rul_model_status(dataset)
        if rul_status["available"]:
            return rul_status
        return {
            "available": False,
            "message": (
                "Isolation Forest anomaly detection is calibrated on NASA C-MAPSS sensor channels and "
                "is therefore NOT AVAILABLE for this dataset."
            ),
        }

    # --------------------------------------------------------------- reporting
    def summary_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for subset_id in NASA_SUBSETS:
            entry = self.entry(subset_id)
            if entry is None:
                continue
            best = entry.get("best_model")
            for model_type, payload in entry.get("models", {}).items():
                val = payload.get("val", {})
                test = payload.get("test", {})
                rows.append(
                    {
                        "subset": subset_id,
                        "model": payload.get("label", model_type),
                        "model_type": model_type,
                        "selected": model_type == best,
                        "val_rmse": val.get("rmse"),
                        "val_mae": val.get("mae"),
                        "val_r2": val.get("r2"),
                        "val_nasa_score": val.get("nasa_score"),
                        "test_rmse": test.get("rmse"),
                        "test_mae": test.get("mae"),
                        "test_r2": test.get("r2"),
                        "test_nasa_score": test.get("nasa_score"),
                        "test_bias": test.get("bias"),
                    }
                )
        return rows

    def status_text(self) -> str:
        trained = self.trained_subsets()
        if not trained:
            return "No trained models found. Run: python -m ml.train"
        return "Trained models: " + ", ".join(
            f"{s} ({self.best_model_name(s).upper() if self.best_model_name(s) else 'n/a'})" for s in trained
        )


def load_training_metrics() -> dict[str, Any]:
    """Load the full metrics payload written by the training pipeline."""
    if METRICS_PATH.exists():
        try:
            return load_json(METRICS_PATH)
        except Exception:  # noqa: BLE001
            pass
    if MODEL_REGISTRY_PATH.exists():
        try:
            return load_json(MODEL_REGISTRY_PATH)
        except Exception:  # noqa: BLE001
            pass
    return {"subsets": {}}


def sensor_symbols() -> dict[str, str]:
    cfg = load_sensor_config()
    return {s["column"]: s["symbol"] for s in cfg["nasa"]["sensors"]}
