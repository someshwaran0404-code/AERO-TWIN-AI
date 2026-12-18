"""Training and validation pipeline for the AERO-TWIN AI predictive maintenance models.

Run from the project root::

    python -m ml.train                       # all subsets, Random Forest + XGBoost
    python -m ml.train --subsets FD001 FD003
    python -m ml.train --models xgb --subsets FD002

Protocol (engine-level, no row-level leakage):
  1. Load NASA training trajectories and compute trailing features per engine.
  2. Split *engines* 80/20 into train / validation sets (seed from settings).
  3. Fit each candidate model on the training engines, score on validation engines.
  4. Refit each candidate on all training engines and score on the official test
     set (last recorded cycle, official RUL file ground truth).
  5. Select the best model per subset by validation RMSE.
  6. Fit the Isolation Forest on healthy early-life rows (RUL >= 100) and
     quantify its detection performance on the test set.
  7. Evaluate the rule-based health classifier against classes derived from the
     official test RUL values.

All numbers written to the registry are measured on this machine from these runs.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

import pandas as pd

from config.settings import (
    METRICS_PATH,
    MODELS_DIR,
    MODEL_REGISTRY_PATH,
    NASA_SUBSETS,
    RANDOM_SEED,
    ROLLING_WINDOW,
    RUL_CAP,
    VALIDATION_ENGINE_FRACTION,
    load_json,
    save_json,
)
from data_engine import nasa_loader
from data_engine.preprocessing import assert_engine_disjoint, cap_rul, engine_level_split
from ml.anomaly_detector import AnomalyDetector
from ml.evaluate import (
    evaluate_anomaly_detector,
    evaluate_health_classifier,
    evaluate_test_predictions,
)
from ml.feature_engineering import FeatureConfig, feature_frame_sorted
from ml.health_classifier import HealthClassifier
from ml.rul_model import MODEL_LABELS, SUPPORTED_MODELS, RULModel, regression_metrics, summarize_importance

Logger = Callable[[str], None]


def train_subset(
    subset_id: str,
    model_types: Iterable[str] = SUPPORTED_MODELS,
    window: int = ROLLING_WINDOW,
    seed: int = RANDOM_SEED,
    cap: int = RUL_CAP,
    log: Logger = print,
) -> dict[str, Any]:
    """Train, validate and register all models for one NASA subset."""
    if subset_id not in NASA_SUBSETS:
        raise ValueError(f"unknown subset '{subset_id}'")
    model_types = list(model_types)
    for model_type in model_types:
        if model_type not in SUPPORTED_MODELS:
            raise ValueError(f"unsupported model type '{model_type}'")

    started = time.time()
    log(f"[{subset_id}] loading NASA training and test trajectories ...")
    train_df = nasa_loader.load_nasa_split(subset_id, "train")
    test_df = nasa_loader.load_nasa_split(subset_id, "test")
    cfg = FeatureConfig(window=window)

    log(f"[{subset_id}] building features ({len(cfg.names())} features, window={window}, delta_lag={cfg.delta_lag}) ...")
    work, features = feature_frame_sorted(train_df, cfg)
    y = cap_rul(work["rul"], cap).to_numpy(dtype=float)
    train_ids, val_ids = engine_level_split(work["engine_id"].tolist(), VALIDATION_ENGINE_FRACTION, seed)
    assert_engine_disjoint(train_ids, val_ids)
    train_mask = work["engine_id"].isin(train_ids).to_numpy()
    val_mask = work["engine_id"].isin(val_ids).to_numpy()
    log(
        f"[{subset_id}] engine-level split: {len(train_ids)} train engines ({int(train_mask.sum()):,} rows), "
        f"{len(val_ids)} validation engines ({int(val_mask.sum()):,} rows); no engine overlap"
    )

    models_payload: dict[str, Any] = {}
    test_per_engine: dict[str, pd.DataFrame] = {}
    for model_type in model_types:
        t0 = time.time()
        val_model = RULModel(
            model_type=model_type,
            feature_names=cfg.names(),
            target_cap=float(cap),
            metadata={"subset_id": subset_id, "seed": seed, "role": "validation"},
        )
        val_model.fit(features.loc[train_mask], y[train_mask])
        val_pred = val_model.predict(features.loc[val_mask])
        val_metrics = regression_metrics(y[val_mask], val_pred)

        full_model = RULModel(
            model_type=model_type,
            feature_names=cfg.names(),
            target_cap=float(cap),
            metadata={
                "subset_id": subset_id,
                "seed": seed,
                "role": "deployment (refit on all training engines)",
                "validation_rmse": val_metrics["rmse"],
            },
        )
        full_model.fit(features, y)
        model_path = full_model.save(MODELS_DIR / f"rul_{subset_id}_{model_type}.joblib")

        test_eval = evaluate_test_predictions(full_model, test_df, cfg)
        test_per_engine[model_type] = test_eval["per_engine"]
        models_payload[model_type] = {
            "label": MODEL_LABELS[model_type],
            "model_path": model_path.name,
            "val": val_metrics,
            "test": test_eval["metrics_last"],
            "test_all_cycles": test_eval["metrics_all"],
            "importance": summarize_importance(full_model, 15),
            "train_seconds": round(time.time() - t0, 2),
        }
        log(
            f"[{subset_id}] {MODEL_LABELS[model_type]}: "
            f"val RMSE {val_metrics['rmse']:.2f} / MAE {val_metrics['mae']:.2f} / R2 {val_metrics['r2']:.3f} | "
            f"test(last cycle) RMSE {test_eval['metrics_last']['rmse']:.2f} / MAE {test_eval['metrics_last']['mae']:.2f} / "
            f"NASA score {test_eval['metrics_last']['nasa_score']:.1f}  ({models_payload[model_type]['train_seconds']} s)"
        )

    best_model = min(models_payload, key=lambda m: models_payload[m]["val"]["rmse"])
    best_per_engine = test_per_engine[best_model].copy()
    best_per_engine.to_csv(MODELS_DIR / f"test_predictions_{subset_id}.csv", index=False)

    # ---- anomaly detection -------------------------------------------------
    log(f"[{subset_id}] fitting Isolation Forest on healthy rows (RUL >= {int(AnomalyDetector().healthy_rul_min)}) ...")
    detector = AnomalyDetector(seed=seed).fit(train_df, rul_column="rul")
    detector_path = detector.save(MODELS_DIR / f"anomaly_{subset_id}.joblib")
    anomaly_eval = evaluate_anomaly_detector(detector, test_df)
    log(
        f"[{subset_id}] anomaly: early-life false-positive rate {anomaly_eval['early_false_positive_rate']:.3f}, "
        f"late-life (RUL<=30) detection rate {anomaly_eval['late_detection_rate']:.3f}, "
        f"engines flagged in last 30 cycles {anomaly_eval['engines_flagged_last_30_cycles_fraction']:.3f}"
    )

    # ---- health classification evaluation -----------------------------------
    anomaly_scores = detector.predict(test_df)
    tmp = test_df[["engine_id", "cycle"]].copy()
    tmp["anomaly_score"] = anomaly_scores["anomaly_score"].to_numpy()
    tmp["anomaly_flag"] = anomaly_scores["anomaly_flag"].to_numpy()
    last_anomaly = tmp.groupby("engine_id", sort=False).tail(1)[["engine_id", "anomaly_score", "anomaly_flag"]]
    health_eval = evaluate_health_classifier(HealthClassifier(), best_per_engine, last_anomaly)
    log(
        f"[{subset_id}] health classifier ({best_model.upper()} RUL + anomaly): "
        f"accuracy {health_eval['accuracy']:.3f}, macro-F1 {health_eval['macro_f1']:.3f}"
    )

    entry: dict[str, Any] = {
        "subset_id": subset_id,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "best_model": best_model,
        "selection_metric": "validation RMSE (rows of held-out engines)",
        "target_cap": int(cap),
        "feature_config": {
            "sensor_columns": list(cfg.sensor_columns),
            "settings_columns": list(cfg.settings_columns),
            "window": cfg.window,
            "delta_lag": cfg.delta_lag,
            "n_features": len(cfg.names()),
        },
        "split": {
            "train_engines": len(train_ids),
            "val_engines": len(val_ids),
            "train_rows": int(train_mask.sum()),
            "val_rows": int(val_mask.sum()),
            "validation_fraction": VALIDATION_ENGINE_FRACTION,
            "seed": seed,
        },
        "models": models_payload,
        "anomaly": {
            "model_path": detector_path.name,
            "sensor_columns": list(detector.sensor_columns),
            "metadata": detector.metadata(),
            "evaluation": anomaly_eval,
        },
        "health": {
            "rul_model": best_model,
            "evaluation": health_eval,
        },
        "train_seconds_total": round(time.time() - started, 1),
    }
    log(f"[{subset_id}] done in {entry['train_seconds_total']} s; selected model: {best_model.upper()} (lowest validation RMSE)")
    return entry


def update_registry(entries: list[dict[str, Any]], log: Logger = print) -> dict[str, Any]:
    registry = load_json(MODEL_REGISTRY_PATH) if MODEL_REGISTRY_PATH.exists() else {"subsets": {}}
    registry.setdefault("subsets", {})
    for entry in entries:
        registry["subsets"][entry["subset_id"]] = entry
    ordered = {key: registry["subsets"][key] for key in NASA_SUBSETS if key in registry["subsets"]}
    registry["subsets"] = ordered
    registry["updated_at"] = datetime.now().isoformat(timespec="seconds")
    registry["protocol"] = {
        "validation": "engine-level 80/20 split, seed 42; rows of held-out engines only",
        "test": "official NASA test set, last recorded cycle per engine, official RUL file ground truth",
        "rul_target_cap": RUL_CAP,
        "health_thresholds": HealthClassifier().thresholds,
    }
    save_json(MODEL_REGISTRY_PATH, registry)
    save_json(METRICS_PATH, registry)
    log(f"registry written: {MODEL_REGISTRY_PATH}  ({', '.join(ordered.keys())})")
    return registry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train AERO-TWIN AI RUL and anomaly models on NASA C-MAPSS")
    parser.add_argument("--subsets", nargs="+", default=list(NASA_SUBSETS.keys()), choices=list(NASA_SUBSETS.keys()))
    parser.add_argument("--models", nargs="+", default=list(SUPPORTED_MODELS), choices=list(SUPPORTED_MODELS))
    parser.add_argument("--window", type=int, default=ROLLING_WINDOW)
    parser.add_argument("--seed", type=int, default=RANDOM_SEED)
    parser.add_argument("--cap", type=int, default=RUL_CAP)
    args = parser.parse_args(argv)

    entries: list[dict[str, Any]] = []
    overall = time.time()
    for subset_id in args.subsets:
        available = nasa_loader.subset_availability().get(subset_id, {})
        if not (available.get("train") and available.get("test") and available.get("rul")):
            print(f"[{subset_id}] skipped: NASA files not found in data/raw/CMAPSS", file=sys.stderr)
            continue
        entries.append(train_subset(subset_id, args.models, window=args.window, seed=args.seed, cap=args.cap))
    if not entries:
        print("No subset was trained.", file=sys.stderr)
        return 1
    registry = update_registry(entries)
    print("\n=== Training summary (measured values) ===")
    for subset_id, entry in registry["subsets"].items():
        for mt, payload in entry["models"].items():
            star = "*" if mt == entry["best_model"] else " "
            print(
                f"{star} {subset_id} {payload['label']:<26} val RMSE {payload['val']['rmse']:6.2f}  "
                f"test RMSE {payload['test']['rmse']:6.2f}  test MAE {payload['test']['mae']:6.2f}  "
                f"test R2 {payload['test']['r2']:6.3f}  NASA score {payload['test']['nasa_score']:8.1f}"
            )
    print(f"total training time: {time.time() - overall:.1f} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
