"""NASA C-MAPSS loader (FD001-FD004), column mapping and RUL label handling.

File format (NASA readme): 26 columns separated by whitespace:
    unit, cycle, setting_1..3, s1..s21
The column definitions live in config/sensor_config.json under "nasa".
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.settings import (
    NASA_SUBSETS,
    RUL_CAP,
    load_sensor_config,
)
from data_engine.data_validator import ValidationReport, validate_table

ENGINE_COLUMN = "engine_id"
CYCLE_COLUMN = "cycle"
SETTING_COLUMNS = ["setting_1", "setting_2", "setting_3"]
SENSOR_COLUMNS = [f"s{i}" for i in range(1, 22)]
NASA_COLUMNS = [ENGINE_COLUMN, CYCLE_COLUMN] + SETTING_COLUMNS + SENSOR_COLUMNS


class NasaDataError(ValueError):
    """Raised when NASA C-MAPSS files are missing or malformed."""


@lru_cache(maxsize=1)
def _sensor_config() -> dict[str, Any]:
    return load_sensor_config()


def nasa_channel_specs() -> list[dict[str, Any]]:
    """Channel metadata for the 21 NASA sensors (official symbols and units)."""
    specs: list[dict[str, Any]] = []
    for sensor in _sensor_config()["nasa"]["sensors"]:
        specs.append(
            {
                "column": sensor["column"],
                "symbol": sensor["symbol"],
                "label": f"{sensor['symbol']} - {sensor['description']}",
                "unit": sensor["unit"],
                "description": sensor["description"],
                "plausible_range": tuple(sensor["plausible_range"]),
            }
        )
    return specs


def nasa_ranges() -> dict[str, tuple[float, float]]:
    return {s["column"]: tuple(s["plausible_range"]) for s in nasa_channel_specs()}


def nasa_labels() -> dict[str, str]:
    return {s["column"]: s["label"] for s in nasa_channel_specs()}


def nasa_units() -> dict[str, str]:
    return {s["column"]: s["unit"] for s in nasa_channel_specs()}


def informative_sensors() -> list[str]:
    return list(_sensor_config()["nasa"].get("informative_sensors", SENSOR_COLUMNS))


def _coerce_26_columns(frame: pd.DataFrame, path: Path) -> pd.DataFrame:
    if frame.shape[1] != 26:
        raise NasaDataError(
            f"{path.name}: expected 26 whitespace-separated columns per NASA C-MAPSS "
            f"documentation, found {frame.shape[1]}"
        )
    frame = frame.copy()
    frame.columns = NASA_COLUMNS
    frame[ENGINE_COLUMN] = pd.to_numeric(frame[ENGINE_COLUMN], errors="coerce")
    frame[CYCLE_COLUMN] = pd.to_numeric(frame[CYCLE_COLUMN], errors="coerce")
    if frame[ENGINE_COLUMN].isna().any() or frame[CYCLE_COLUMN].isna().any():
        raise NasaDataError(f"{path.name}: non-numeric unit or cycle values found")
    frame[ENGINE_COLUMN] = frame[ENGINE_COLUMN].round().astype(int)
    frame[CYCLE_COLUMN] = frame[CYCLE_COLUMN].round().astype(int)
    for column in SETTING_COLUMNS + SENSOR_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def read_nasa_txt(path: str | Path, has_header: bool = False) -> pd.DataFrame:
    """Read a NASA C-MAPSS train/test text file into a typed DataFrame."""
    path = Path(path)
    if not path.exists():
        raise NasaDataError(f"NASA C-MAPSS file not found: {path}")
    try:
        frame = pd.read_csv(
            path,
            sep=r"\s+",
            header=0 if has_header else None,
            engine="c",
            na_values=["NaN", "nan", "NA", "?"],
        )
    except Exception as exc:  # noqa: BLE001
        raise NasaDataError(f"failed to parse {path.name}: {exc}") from exc
    frame = frame.dropna(axis=1, how="all")
    frame = _coerce_26_columns(frame, path)
    frame = frame.sort_values([ENGINE_COLUMN, CYCLE_COLUMN], kind="mergesort").reset_index(drop=True)
    return frame


def read_rul_file(path: str | Path) -> pd.Series:
    """Read an official RUL_FDxxx.txt file -> Series indexed by engine unit."""
    path = Path(path)
    if not path.exists():
        raise NasaDataError(f"NASA RUL file not found: {path}")
    values = pd.read_csv(path, sep=r"\s+", header=None, engine="c").iloc[:, 0]
    values = pd.to_numeric(values, errors="coerce")
    if values.isna().any():
        raise NasaDataError(f"{path.name}: non-numeric RUL values found")
    return pd.Series(values.to_numpy(), index=np.arange(1, len(values) + 1), name="rul_at_last_cycle")


def add_training_rul(frame: pd.DataFrame) -> pd.DataFrame:
    """True run-to-failure RUL for the training trajectories: last cycle - cycle."""
    frame = frame.copy()
    last = frame.groupby(ENGINE_COLUMN)[CYCLE_COLUMN].transform("max")
    frame["rul"] = (last - frame[CYCLE_COLUMN]).astype(int)
    return frame


def add_test_rul(frame: pd.DataFrame, rul_at_end: pd.Series) -> pd.DataFrame:
    """Ground-truth RUL for test trajectories.

    The official RUL file gives the remaining life at the *last* recorded cycle
    of each test engine.  For earlier cycles the ground truth is obtained by
    adding the number of cycles elapsed since that last cycle.
    """
    frame = frame.copy()
    last = frame.groupby(ENGINE_COLUMN)[CYCLE_COLUMN].transform("max")
    end_rul = frame[ENGINE_COLUMN].map(rul_at_end)
    if end_rul.isna().any():
        missing = sorted(frame.loc[end_rul.isna(), ENGINE_COLUMN].unique().tolist())
        raise NasaDataError(f"RUL file is missing entries for engine(s): {missing[:10]}")
    frame["rul"] = (end_rul + (last - frame[CYCLE_COLUMN])).astype(int)
    return frame


def load_nasa_split(subset_id: str, split: str = "train", cap_rul: int | None = None) -> pd.DataFrame:
    """Load one NASA subset split with engine_id, cycle, sensors and RUL labels.

    Parameters
    ----------
    subset_id : FD001 .. FD004
    split     : "train" (run-to-failure, RUL derived) or "test" (RUL from file)
    cap_rul   : optionally add a column ``rul_capped`` = min(rul, cap_rul)
    """
    if subset_id not in NASA_SUBSETS:
        raise NasaDataError(f"unknown NASA subset '{subset_id}' (expected FD001-FD004)")
    subset = NASA_SUBSETS[subset_id]
    if split == "train":
        frame = read_nasa_txt(subset.train_path)
        frame = add_training_rul(frame)
    elif split == "test":
        frame = read_nasa_txt(subset.test_path)
        rul = read_rul_file(subset.rul_path)
        frame = add_test_rul(frame, rul)
    else:
        raise NasaDataError("split must be 'train' or 'test'")
    if cap_rul is not None:
        frame["rul_capped"] = frame["rul"].clip(upper=cap_rul).astype(float)
    return frame


def load_test_truth(subset_id: str) -> pd.DataFrame:
    """Official last-cycle ground truth for a NASA test subset."""
    subset = NASA_SUBSETS[subset_id]
    rul = read_rul_file(subset.rul_path)
    test = read_nasa_txt(subset.test_path)
    last = test.groupby(ENGINE_COLUMN)[CYCLE_COLUMN].max()
    truth = pd.DataFrame({"unit": rul.index, "last_cycle": last.reindex(rul.index).to_numpy(), "rul_true": rul.to_numpy()})
    return truth


def validate_nasa_frame(frame: pd.DataFrame, name: str = "NASA C-MAPSS") -> ValidationReport:
    """Validate a loaded NASA frame against documented plausible ranges."""
    numeric = SETTING_COLUMNS + SENSOR_COLUMNS
    report = validate_table(
        frame,
        numeric_columns=numeric,
        labels=nasa_labels(),
        units=nasa_units(),
        ranges=nasa_ranges(),
        engine_column=ENGINE_COLUMN,
        cycle_column=CYCLE_COLUMN,
        dataset_name=name,
        kind="NASA C-MAPSS",
    )
    # NASA unit/settings ranges are wide; range violations are informational.
    return report


def dataset_summary(frame: pd.DataFrame) -> dict[str, Any]:
    """High-level facts about a NASA split."""
    per_engine = frame.groupby(ENGINE_COLUMN)[CYCLE_COLUMN].agg(["count", "min", "max"])
    return {
        "n_rows": int(len(frame)),
        "n_engines": int(per_engine.shape[0]),
        "cycles_min": int(per_engine["count"].min()) if len(per_engine) else 0,
        "cycles_max": int(per_engine["count"].max()) if len(per_engine) else 0,
        "cycles_mean": float(per_engine["count"].mean()) if len(per_engine) else 0.0,
        "settings": SETTING_COLUMNS,
        "sensors": SENSOR_COLUMNS,
        "has_rul": "rul" in frame.columns,
    }


def subset_availability() -> dict[str, dict[str, Any]]:
    """Which NASA files are present locally for each subset."""
    result: dict[str, dict[str, Any]] = {}
    for subset_id, subset in NASA_SUBSETS.items():
        result[subset_id] = {
            "train": subset.train_path.exists(),
            "test": subset.test_path.exists(),
            "rul": subset.rul_path.exists(),
            "conditions": subset.conditions,
            "fault_modes": subset.fault_modes,
            "train_engines": subset.train_engines,
            "test_engines": subset.test_engines,
        }
    return result


def add_capped_rul(frame: pd.DataFrame, cap: int = RUL_CAP) -> pd.DataFrame:
    frame = frame.copy()
    frame["rul_capped"] = frame["rul"].clip(upper=cap).astype(float)
    return frame
