"""Feature engineering, metrics, model registry and validated RUL inference."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from config.settings import RUL_CAP
from data_engine.dataset_loader import synthetic_sample_dataset
from ml.feature_engineering import FeatureConfig, build_feature_frame, last_cycle_indices
from ml.health_classifier import anomaly_status, rul_status
from ml.predict import predict_engine, predict_fleet
from ml.rul_model import make_regressor, nasa_score, regression_metrics


def test_nasa_score_is_zero_for_perfect_prediction():
    assert nasa_score(np.array([100.0, 50.0]), np.array([100.0, 50.0])) == pytest.approx(0.0)


def test_nasa_score_penalises_late_predictions_more():
    late = nasa_score(np.array([100.0]), np.array([110.0]))
    early = nasa_score(np.array([100.0]), np.array([90.0]))
    assert late > early > 0


def test_regression_metrics_perfect_and_imperfect():
    y = np.array([10.0, 20.0, 30.0])
    perfect = regression_metrics(y, y)
    assert perfect["rmse"] == pytest.approx(0.0)
    assert perfect["r2"] == pytest.approx(1.0)
    imperfect = regression_metrics(y, y + np.array([1.0, -1.0, 1.0]))
    assert imperfect["rmse"] > 0
    assert imperfect["mae"] > 0
    assert imperfect["r2"] < 1.0


def test_random_forest_regressor_fits_tiny_data():
    rng = np.random.default_rng(0)
    X = rng.normal(size=(40, 3))
    y = X @ np.array([1.5, -2.0, 0.5]) + 20.0
    model = make_regressor("rf").fit(X, y)
    pred = model.predict(X)
    assert pred.shape == y.shape
    assert np.mean(np.abs(pred - y)) < 10.0


def test_feature_frame_adds_rolling_features_without_row_loss():
    rows = []
    for engine in (1, 2):
        for cycle in range(1, 31):
            rows.append({"engine_id": engine, "cycle": cycle, "s2": 640.0 + cycle, "s3": 1590.0 + cycle, "setting_1": 0.0})
    frame = pd.DataFrame(rows)
    cfg = FeatureConfig(sensor_columns=("s2", "s3"), settings_columns=("setting_1",))
    features = build_feature_frame(frame, config=cfg)
    assert len(features) == len(frame)
    for column in ("s2_raw", "s2_rmean5", "s2_rstd5", "s2_delta10", "setting_1_raw"):
        assert column in features.columns
    assert "egt" not in features.columns
    # rolling windows restart per engine: engine 2's first row averages only engine 2 history
    assert features["s2_rmean5"].iloc[30] == pytest.approx(641.0)


def test_last_cycle_indices():
    frame = pd.DataFrame({"engine_id": [1, 1, 2, 2, 2], "cycle": [1, 2, 1, 2, 3]})
    idx = last_cycle_indices(frame)
    assert list(frame.loc[idx, "cycle"]) == [2, 3]


def test_health_status_thresholds():
    assert rul_status(100.0) == "NORMAL"
    assert rul_status(40.0) == "WARNING"
    assert rul_status(10.0) == "CRITICAL"
    assert rul_status(None) is None
    assert anomaly_status(0.5) == "NORMAL"
    assert anomaly_status(1.3) == "WARNING"
    assert anomaly_status(2.0) == "CRITICAL"


def test_model_registry_lists_all_trained_subsets(model_manager):
    trained = model_manager.trained_subsets()
    assert {"FD001", "FD002", "FD003", "FD004"} <= set(trained)
    assert model_manager.best_model_name("FD001") in {"rf", "xgb"}
    rows = model_manager.summary_rows()
    assert rows
    assert any(row.get("selected") for row in rows)


def test_predict_fleet_on_fd001_test(fd001_test, model_manager):
    frame = predict_fleet(fd001_test, model_manager)
    assert len(frame) == 100
    required = {"engine_id", "rul_pred", "rul_true", "anomaly_score", "anomaly_flag", "health_status"}
    assert required <= set(frame.columns)
    cap = model_manager.target_cap("FD001")
    assert frame["rul_pred"].between(0, cap).all()
    assert frame["anomaly_score"].notna().all()
    assert set(frame["health_status"]) <= {"NORMAL", "WARNING", "CRITICAL"}


def test_predict_engine_trajectory(fd001_test, model_manager):
    prediction = predict_engine(fd001_test, 1, model_manager)
    assert prediction.available
    assert prediction.subset_id == "FD001"
    assert prediction.rul_pred_last >= 0
    assert not prediction.per_cycle.empty
    assert {"cycle", "rul_pred", "anomaly_score", "anomaly_flag"} <= set(prediction.per_cycle.columns)
    assert prediction.per_cycle["cycle"].max() == prediction.cycle_last


def test_rul_status_not_available_for_custom_dataset(model_manager):
    custom = synthetic_sample_dataset()
    assert custom is not None
    status = model_manager.rul_model_status(custom)
    assert not status["available"]
    assert status.get("message")
