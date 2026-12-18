"""High-level inference: RUL prediction, anomaly detection and health status per engine."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from data_engine.dataset_loader import LoadedDataset
from ml.feature_engineering import feature_frame_sorted
from ml.health_classifier import HealthAssessment, HealthClassifier
from ml.model_manager import ModelManager
from ml.rul_model import summarize_importance


@dataclass
class EnginePrediction:
    engine_id: Any
    available: bool
    message: str = ""
    subset_id: str | None = None
    model_type: str | None = None
    model_label: str | None = None
    target_cap: float = 125.0
    cycle_last: int | None = None
    rul_pred_last: float | None = None
    rul_true_last: float | None = None
    anomaly_score: float | None = None
    anomaly_class: str | None = None
    anomaly_flag: bool | None = None
    anomaly_cycle: int | None = None
    affected_sensors: list[str] = field(default_factory=list)
    health: HealthAssessment = field(default_factory=lambda: HealthAssessment(status="NOT AVAILABLE"))
    per_cycle: pd.DataFrame = field(default_factory=pd.DataFrame)
    importance: list[dict[str, Any]] = field(default_factory=list)


def predict_engine(
    dataset: LoadedDataset | None,
    engine_id: Any,
    manager: ModelManager,
    model_type: str | None = None,
) -> EnginePrediction:
    """Run the validated AI pipeline for one engine of a NASA dataset."""
    status = manager.rul_model_status(dataset)
    if dataset is None or not status["available"]:
        return EnginePrediction(
            engine_id=engine_id,
            available=False,
            message=status["message"],
        )
    subset_id = dataset.subset_id
    assert subset_id is not None
    model = manager.load_rul_model(subset_id, model_type or status["model"])
    detector = manager.load_anomaly_detector(subset_id)
    cfg = manager.feature_config(subset_id)
    engine_df = dataset.engine_frame(engine_id)
    if engine_df.empty:
        return EnginePrediction(engine_id=engine_id, available=False, message=f"Engine {engine_id} not found in dataset.")

    work, features = feature_frame_sorted(engine_df, cfg)
    rul_pred = model.predict(features)
    anomaly = detector.predict(work)
    per_cycle = pd.DataFrame(
        {
            "cycle": work["cycle"].to_numpy(),
            "rul_pred": rul_pred,
            "anomaly_score": anomaly["anomaly_score"].to_numpy(),
            "anomaly_flag": anomaly["anomaly_flag"].to_numpy(),
            "anomaly_class": anomaly["anomaly_class"].to_numpy(),
            "rul_true": work["rul"].to_numpy(dtype=float) if "rul" in work.columns else np.nan,
        }
    )
    last_cycle = int(work["cycle"].iloc[-1])
    last_row = work.iloc[-1]
    explanation = detector.explain(last_row, top_n=4)
    rul_last = float(rul_pred[-1])
    score_last = float(explanation["anomaly_score"])
    flag_last = bool(explanation["anomaly_flag"])
    rul_true_last = float(work["rul"].iloc[-1]) if "rul" in work.columns and pd.notna(work["rul"].iloc[-1]) else None

    # first anomaly detection within the last 60 cycles of the trajectory
    tail = per_cycle[per_cycle["anomaly_flag"] & (per_cycle["cycle"] > last_cycle - 60)]
    anomaly_cycle = int(tail["cycle"].iloc[0]) if not tail.empty else None

    classifier = HealthClassifier()
    health = classifier.classify(rul=rul_last, anomaly_score=score_last, anomaly_flag=flag_last)

    return EnginePrediction(
        engine_id=engine_id,
        available=True,
        message=status["message"],
        subset_id=subset_id,
        model_type=model.model_type,
        model_label=model.label,
        target_cap=model.target_cap,
        cycle_last=last_cycle,
        rul_pred_last=rul_last,
        rul_true_last=rul_true_last,
        anomaly_score=score_last,
        anomaly_class=str(explanation["anomaly_class"]),
        anomaly_flag=flag_last,
        anomaly_cycle=anomaly_cycle,
        affected_sensors=list(explanation["affected_sensors"]),
        health=health,
        per_cycle=per_cycle,
        importance=summarize_importance(model, top_n=15),
    )


def predict_fleet(
    dataset: LoadedDataset | None,
    manager: ModelManager,
    model_type: str | None = None,
) -> pd.DataFrame:
    """Last-cycle RUL, anomaly score and health status for every engine in a NASA dataset."""
    status = manager.rul_model_status(dataset)
    columns = [
        "engine_id", "cycle_last", "rul_pred", "rul_true", "error", "anomaly_score",
        "anomaly_flag", "anomaly_class", "health_status", "anomaly_cycle", "affected_sensors",
    ]
    if dataset is None or not status["available"]:
        empty = pd.DataFrame(columns=columns)
        empty.attrs["message"] = status["message"]
        return empty
    subset_id = dataset.subset_id
    assert subset_id is not None
    model = manager.load_rul_model(subset_id, model_type or status["model"])
    detector = manager.load_anomaly_detector(subset_id)
    cfg = manager.feature_config(subset_id)
    work, features = feature_frame_sorted(dataset.df, cfg)
    rul_pred = model.predict(features)
    anomaly = detector.predict(work)
    frame = work[["engine_id", "cycle"]].copy()
    frame["rul_pred"] = rul_pred
    frame["anomaly_score"] = anomaly["anomaly_score"].to_numpy()
    frame["anomaly_flag"] = anomaly["anomaly_flag"].to_numpy()
    frame["anomaly_class"] = anomaly["anomaly_class"].to_numpy()
    if "rul" in work.columns:
        frame["rul_true"] = work["rul"].to_numpy(dtype=float)
    else:
        frame["rul_true"] = np.nan
    frame["source_index"] = np.arange(len(frame))
    last = frame.groupby("engine_id", sort=False).tail(1).copy()
    last = last.rename(columns={"cycle": "cycle_last"})
    last["error"] = last["rul_pred"] - last["rul_true"]

    rows: list[dict[str, Any]] = []
    last_positions = frame.groupby("engine_id", sort=False).tail(1).index
    work_last = work.loc[last_positions]
    classifier = HealthClassifier()
    for (_, last_row), (_, source_row) in zip(last.iterrows(), work_last.iterrows()):
        explanation = detector.explain(source_row, top_n=3)
        cycle_last = int(last_row["cycle_last"])
        tail = frame[(frame["engine_id"] == last_row["engine_id"]) & frame["anomaly_flag"] & (frame["cycle"] > cycle_last - 60)]
        anomaly_cycle = int(tail["cycle"].iloc[0]) if not tail.empty else None
        health = classifier.classify(
            rul=float(last_row["rul_pred"]),
            anomaly_score=float(explanation["anomaly_score"]),
            anomaly_flag=bool(explanation["anomaly_flag"]),
        )
        rows.append(
            {
                "engine_id": last_row["engine_id"],
                "cycle_last": cycle_last,
                "rul_pred": float(last_row["rul_pred"]),
                "rul_true": float(last_row["rul_true"]) if pd.notna(last_row["rul_true"]) else np.nan,
                "error": float(last_row["error"]) if pd.notna(last_row["error"]) else np.nan,
                "anomaly_score": float(explanation["anomaly_score"]),
                "anomaly_flag": bool(explanation["anomaly_flag"]),
                "anomaly_class": explanation["anomaly_class"],
                "health_status": health.status,
                "anomaly_cycle": anomaly_cycle,
                "affected_sensors": "; ".join(explanation["affected_sensors"]),
            }
        )
    result = pd.DataFrame(rows, columns=columns)
    result["engine_id"] = result["engine_id"].astype(last["engine_id"].dtype)
    result.attrs["message"] = status["message"]
    result.attrs["model_type"] = model.model_type
    return result


def fleet_to_timeseries(dataset: LoadedDataset, manager: ModelManager, model_type: str | None = None) -> pd.DataFrame:
    """RUL prediction and anomaly score for every cycle of every engine.

    Used by the performance / AI pages to plot trajectories and anomaly timelines.
    """
    status = manager.rul_model_status(dataset)
    if dataset is None or not status["available"]:
        return pd.DataFrame()
    subset_id = dataset.subset_id
    assert subset_id is not None
    model = manager.load_rul_model(subset_id, model_type or status["model"])
    detector = manager.load_anomaly_detector(subset_id)
    cfg = manager.feature_config(subset_id)
    work, features = feature_frame_sorted(dataset.df, cfg)
    out = work[["engine_id", "cycle"]].copy()
    out["rul_pred"] = model.predict(features)
    anomaly = detector.predict(work)
    out["anomaly_score"] = anomaly["anomaly_score"].to_numpy()
    out["anomaly_flag"] = anomaly["anomaly_flag"].to_numpy()
    out["anomaly_class"] = anomaly["anomaly_class"].to_numpy()
    if "rul" in work.columns:
        out["rul_true"] = work["rul"].to_numpy(dtype=float)
    return out
