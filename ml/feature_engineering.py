"""Feature engineering for C-MAPSS-style run-to-failure trajectories.

All rolling features are computed per engine using *trailing* windows only, so
no future information leaks into a feature row.  Features are computed before
the engine-level train/validation split; because each engine's features depend
only on that engine's own past, this cannot leak validation engines into
training.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np
import pandas as pd

from config.settings import ROLLING_WINDOW
from data_engine import nasa_loader

DEFAULT_FEATURE_SENSORS: tuple[str, ...] = tuple(nasa_loader.informative_sensors())
DEFAULT_SETTINGS: tuple[str, ...] = ("setting_1", "setting_2", "setting_3")
DELTA_LAG = 10


@dataclass(frozen=True)
class FeatureConfig:
    sensor_columns: tuple[str, ...] = DEFAULT_FEATURE_SENSORS
    settings_columns: tuple[str, ...] = DEFAULT_SETTINGS
    window: int = ROLLING_WINDOW
    delta_lag: int = DELTA_LAG
    include_raw: bool = True
    include_rolling_mean: bool = True
    include_rolling_std: bool = True
    include_delta: bool = True

    def names(self) -> list[str]:
        return feature_names(
            list(self.sensor_columns), list(self.settings_columns), self.window, self.delta_lag,
            self.include_raw, self.include_rolling_mean, self.include_rolling_std, self.include_delta,
        )


def feature_names(
    sensor_columns: Sequence[str],
    settings_columns: Sequence[str] = DEFAULT_SETTINGS,
    window: int = ROLLING_WINDOW,
    delta_lag: int = DELTA_LAG,
    include_raw: bool = True,
    include_rolling_mean: bool = True,
    include_rolling_std: bool = True,
    include_delta: bool = True,
) -> list[str]:
    names: list[str] = []
    for col in settings_columns:
        names.append(f"{col}_raw")
    for col in sensor_columns:
        if include_raw:
            names.append(f"{col}_raw")
        if include_rolling_mean:
            names.append(f"{col}_rmean{window}")
        if include_rolling_std:
            names.append(f"{col}_rstd{window}")
        if include_delta:
            names.append(f"{col}_delta{delta_lag}")
    return names


def build_feature_frame(
    df: pd.DataFrame,
    sensor_columns: Sequence[str] | None = None,
    settings_columns: Sequence[str] | None = None,
    window: int = ROLLING_WINDOW,
    delta_lag: int = DELTA_LAG,
    engine_column: str = "engine_id",
    cycle_column: str = "cycle",
    config: FeatureConfig | None = None,
) -> pd.DataFrame:
    """Build the model feature frame aligned row-by-row with ``df``.

    ``df`` must contain engine_column and cycle_column and should be sorted by
    engine and cycle (it is sorted defensively here).
    """
    if config is None:
        if sensor_columns is None:
            sensor_columns = DEFAULT_FEATURE_SENSORS
        if settings_columns is None:
            available = [c for c in DEFAULT_SETTINGS if c in df.columns]
            settings_columns = available
        config = FeatureConfig(
            sensor_columns=tuple(sensor_columns),
            settings_columns=tuple(settings_columns),
            window=window,
            delta_lag=delta_lag,
        )
    sensor_columns = list(config.sensor_columns)
    settings_columns = list(config.settings_columns)
    missing = [c for c in sensor_columns + settings_columns if c not in df.columns]
    if missing:
        raise KeyError(f"feature columns missing from dataset: {missing}")

    work = df.sort_values([engine_column, cycle_column], kind="mergesort")
    parts: list[pd.DataFrame] = []
    if settings_columns:
        parts.append(work[settings_columns].astype(float).add_suffix("_raw"))

    grouped = work.groupby(engine_column, sort=False)
    n = len(work)
    window = max(int(config.window), 1)
    lag = max(int(config.delta_lag), 1)
    arrays: dict[str, np.ndarray] = {}
    if config.include_rolling_mean or config.include_rolling_std or config.include_delta:
        # rolling mean
        if config.include_rolling_mean:
            rolled = grouped[sensor_columns].rolling(window, min_periods=1).mean()
            rolled = rolled.reset_index(level=0, drop=True).sort_index()
            for col in sensor_columns:
                arrays[f"{col}_rmean{window}"] = rolled[col].to_numpy(dtype=float)
        if config.include_rolling_std:
            rolled = grouped[sensor_columns].rolling(window, min_periods=1).std()
            rolled = rolled.reset_index(level=0, drop=True).sort_index()
            for col in sensor_columns:
                arrays[f"{col}_rstd{window}"] = rolled[col].fillna(0.0).to_numpy(dtype=float)
        if config.include_delta:
            shifted = grouped[sensor_columns].shift(lag)
            shifted.index = work.index
            for col in sensor_columns:
                base = work[col].astype(float).to_numpy()
                previous = shifted[col].to_numpy(dtype=float)
                delta = np.where(np.isnan(previous), 0.0, base - previous)
                arrays[f"{col}_delta{lag}"] = delta
    if config.include_raw:
        for col in sensor_columns:
            arrays[f"{col}_raw"] = work[col].to_numpy(dtype=float)

    frame = pd.concat(parts + [pd.DataFrame(arrays, index=work.index)], axis=1) if parts else pd.DataFrame(arrays, index=work.index)
    frame = frame.reindex(columns=config.names())
    frame.index = work.index
    # restore the caller's row order
    frame = frame.reindex(df.index)
    return frame.astype(float)


def last_cycle_indices(df: pd.DataFrame, engine_column: str = "engine_id", cycle_column: str = "cycle") -> pd.Index:
    """Index labels of the last recorded cycle of each engine."""
    ordered = df.sort_values([engine_column, cycle_column], kind="mergesort")
    return pd.Index(ordered.groupby(engine_column, sort=False).tail(1).index)


def feature_frame_sorted(
    df: pd.DataFrame,
    config: FeatureConfig,
    engine_column: str = "engine_id",
    cycle_column: str = "cycle",
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (sorted_df, feature_frame) with a clean RangeIndex.

    Used by training and prediction so that both always see identical row order.
    """
    work = df.sort_values([engine_column, cycle_column], kind="mergesort").reset_index(drop=True)
    features = build_feature_frame(
        work,
        engine_column=engine_column,
        cycle_column=cycle_column,
        config=config,
    )
    return work, features
