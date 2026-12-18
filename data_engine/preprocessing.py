"""Preprocessing helpers: RUL labels, engine-level splits, ordering and summaries."""
from __future__ import annotations

from typing import Any, Iterable

import numpy as np
import pandas as pd

from config.settings import RANDOM_SEED, RUL_CAP, VALIDATION_ENGINE_FRACTION


def engine_level_split(
    engine_ids: Iterable[Any],
    validation_fraction: float = VALIDATION_ENGINE_FRACTION,
    seed: int = RANDOM_SEED,
) -> tuple[list[Any], list[Any]]:
    """Split engines (not rows) into training and validation sets.

    All rows of a given engine end up in exactly one side, which prevents
    engine-level leakage between training and validation.
    """
    ids = list(dict.fromkeys(engine_ids))
    if len(ids) < 2:
        return ids, []
    if not 0.0 < validation_fraction < 1.0:
        raise ValueError("validation_fraction must be in (0, 1)")
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(ids))
    n_val = int(round(len(ids) * validation_fraction))
    n_val = min(max(n_val, 1), len(ids) - 1)
    val_ids = [ids[i] for i in order[:n_val]]
    train_ids = [ids[i] for i in order[n_val:]]
    return train_ids, val_ids


def assert_engine_disjoint(train_engines: Iterable[Any], val_engines: Iterable[Any]) -> None:
    overlap = set(train_engines) & set(val_engines)
    if overlap:
        raise AssertionError(f"engine-level leakage detected: {sorted(map(str, overlap))[:10]}")


def add_rul_from_life(frame: pd.DataFrame, engine_column: str = "engine_id", cycle_column: str = "cycle") -> pd.DataFrame:
    """RUL = last observed cycle - current cycle (assumes run-to-failure data)."""
    out = frame.copy()
    last = out.groupby(engine_column)[cycle_column].transform("max")
    out["rul"] = (last - out[cycle_column]).astype(int)
    return out


def cap_rul(rul: pd.Series, cap: int = RUL_CAP) -> pd.Series:
    """Piecewise-linear RUL target: min(RUL, cap). Standard C-MAPSS practice."""
    return rul.clip(upper=cap).astype(float)


def sort_time_series(frame: pd.DataFrame, engine_column: str, cycle_column: str) -> pd.DataFrame:
    return frame.sort_values([engine_column, cycle_column], kind="mergesort").reset_index(drop=True)


def engine_summary(frame: pd.DataFrame, engine_column: str, cycle_column: str) -> pd.DataFrame:
    grouped = frame.groupby(engine_column)[cycle_column]
    return pd.DataFrame(
        {
            "n_cycles": grouped.count(),
            "first_cycle": grouped.min(),
            "last_cycle": grouped.max(),
        }
    )


def missing_value_report(frame: pd.DataFrame) -> dict[str, int]:
    counts = frame.isna().sum()
    return {str(k): int(v) for k, v in counts.items() if int(v) > 0}


def handle_missing(frame: pd.DataFrame, numeric_columns: list[str], strategy: str = "drop") -> pd.DataFrame:
    """Handle missing measurement values.

    strategy='drop'    : drop rows with any missing mapped measurement
    strategy='ffill'   : forward-fill within each engine then drop remaining
    strategy='median'  : replace with the column median
    """
    out = frame.copy()
    cols = [c for c in numeric_columns if c in out.columns]
    if strategy == "drop":
        return out.dropna(subset=cols).reset_index(drop=True)
    if strategy == "ffill":
        if "engine_id" in out.columns:
            out[cols] = out.groupby("engine_id", sort=False)[cols].ffill()
        else:
            out[cols] = out[cols].ffill()
        return out.dropna(subset=cols).reset_index(drop=True)
    if strategy == "median":
        for column in cols:
            median = out[column].median()
            out[column] = out[column].fillna(0.0 if pd.isna(median) else median)
        return out.reset_index(drop=True)
    raise ValueError("strategy must be 'drop', 'ffill' or 'median'")


def to_si_summary(rows: list[dict[str, Any]]) -> pd.DataFrame:
    return pd.DataFrame(rows)
