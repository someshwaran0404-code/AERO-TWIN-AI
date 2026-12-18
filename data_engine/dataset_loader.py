"""Unified dataset facade.

A :class:`LoadedDataset` is the single internal representation consumed by the
dashboard, AI pages and report generator.  Two kinds are supported:

* NASA C-MAPSS (raw published units, 21 sensors, engine_id/cycle/rul)
* User-uploaded custom datasets (mapped canonical parameters in SI units)
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from config.settings import (
    NASA_SUBSETS,
    PROCESSED_DATA_DIR,
    DatasetKind,
    load_sensor_config,
)
from data_engine import nasa_loader
from data_engine.custom_loader import CustomDataError, RawTable
from data_engine.data_validator import ValidationReport, validate_table
from data_engine.preprocessing import sort_time_series
from data_engine.sensor_mapper import MappingSpec, SensorMapper


@dataclass
class ChannelSpec:
    column: str
    key: str
    label: str
    unit: str
    description: str = ""
    symbol: str | None = None

    @property
    def short_label(self) -> str:
        return self.symbol or self.label

    @property
    def display_name(self) -> str:
        return f"{self.short_label} [{self.unit}]"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "ChannelSpec":
        return cls(**payload)


@dataclass
class LoadedDataset:
    name: str
    kind: DatasetKind
    df: pd.DataFrame
    channels: list[ChannelSpec]
    engine_column: str = "engine_id"
    cycle_column: str | None = "cycle"
    rul_column: str | None = None
    rul_is_ground_truth: bool = False
    source_path: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    validation: ValidationReport | None = None
    available_parameters: dict[str, str | None] = field(default_factory=dict)
    mapping: MappingSpec | None = None
    subset_id: str | None = None

    # ------------------------------------------------------------- properties
    @property
    def engine_ids(self) -> list[Any]:
        if self.engine_column not in self.df.columns:
            return []
        return self.df[self.engine_column].drop_duplicates().tolist()

    @property
    def n_engines(self) -> int:
        return len(self.engine_ids)

    @property
    def n_rows(self) -> int:
        return int(len(self.df))

    @property
    def has_rul(self) -> bool:
        return bool(self.rul_column and self.rul_column in self.df.columns and self.df[self.rul_column].notna().any())

    @property
    def has_rul_ground_truth(self) -> bool:
        return self.has_rul and self.rul_is_ground_truth

    @property
    def is_timeseries(self) -> bool:
        return bool(self.cycle_column and self.cycle_column in self.df.columns)

    @property
    def is_nasa(self) -> bool:
        return self.kind == DatasetKind.NASA_CMAPSS

    @property
    def channel_columns(self) -> list[str]:
        return [c.column for c in self.channels]

    def channel(self, column: str) -> ChannelSpec | None:
        for spec in self.channels:
            if spec.column == column:
                return spec
        return None

    def channel_by_key(self, key: str) -> ChannelSpec | None:
        for spec in self.channels:
            if spec.key == key:
                return spec
        return None

    # ------------------------------------------------------------------ access
    def engine_frame(self, engine_id: Any) -> pd.DataFrame:
        frame = self.df[self.df[self.engine_column] == engine_id]
        if self.cycle_column and self.cycle_column in frame.columns:
            frame = frame.sort_values(self.cycle_column, kind="mergesort")
        return frame.reset_index(drop=True)

    def latest_row(self, engine_id: Any) -> pd.Series:
        frame = self.engine_frame(engine_id)
        if frame.empty:
            raise KeyError(f"engine {engine_id!r} not in dataset")
        return frame.iloc[-1]

    def cycle_count(self, engine_id: Any) -> int:
        return int(len(self.engine_frame(engine_id)))

    def info_rows(self) -> list[dict[str, Any]]:
        """Dataset facts for the Overview page and reports."""
        rows = [
            {"label": "Dataset", "value": self.name, "provenance": self.kind.value},
            {"label": "Type", "value": self.kind.value, "provenance": "DATASET"},
            {"label": "Rows", "value": f"{self.n_rows:,}", "provenance": "DATASET"},
            {"label": "Engines / units", "value": str(self.n_engines), "provenance": "DATASET"},
            {"label": "Channels", "value": str(len(self.channels)), "provenance": "DATASET"},
            {
                "label": "RUL ground truth",
                "value": "available (user-provided)" if self.has_rul_ground_truth and not self.is_nasa
                else ("available (NASA official)" if self.has_rul_ground_truth else "NOT AVAILABLE"),
                "provenance": "DATASET",
            },
            {
                "label": "Validation",
                "value": self.validation.status if self.validation else "not run",
                "provenance": "DATASET",
            },
            {"label": "Source", "value": Path(self.source_path).name if self.source_path else "generated", "provenance": "DATASET"},
        ]
        if self.kind == DatasetKind.SYNTHETIC:
            rows.append({"label": "Origin", "value": "SYNTHETIC - not real aircraft data", "provenance": "SIMULATED"})
        return rows

    def parameter_availability_rows(self) -> list[dict[str, Any]]:
        """Canonical parameters with their mapped channel or NOT AVAILABLE."""
        mapper = SensorMapper()
        rows: list[dict[str, Any]] = []
        for key in mapper.parameters_list():
            column = self.available_parameters.get(key)
            spec = self.channel_by_key(key)
            if spec is not None:
                rows.append({"parameter": mapper.parameter_label(key), "key": key,
                             "status": f"AVAILABLE - {spec.label} [{spec.unit}]", "available": True})
            elif column:
                rows.append({"parameter": mapper.parameter_label(key), "key": key,
                             "status": f"AVAILABLE - {column}", "available": True})
            else:
                rows.append({"parameter": mapper.parameter_label(key), "key": key,
                             "status": "NOT AVAILABLE", "available": False})
        return rows

    # ------------------------------------------------------------- persistence
    def to_meta(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind.value,
            "channels": [c.to_dict() for c in self.channels],
            "engine_column": self.engine_column,
            "cycle_column": self.cycle_column,
            "rul_column": self.rul_column,
            "rul_is_ground_truth": self.rul_is_ground_truth,
            "source_path": self.source_path,
            "meta": self.meta,
            "validation": self.validation.to_dict() if self.validation else None,
            "available_parameters": self.available_parameters,
            "mapping": self.mapping.as_dict() if self.mapping else None,
            "subset_id": self.subset_id,
        }

    def save_processed(self) -> Path:
        safe = safe_dataset_name(self.name)
        PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
        csv_path = PROCESSED_DATA_DIR / f"{safe}.csv"
        meta_path = PROCESSED_DATA_DIR / f"{safe}.meta.json"
        self.df.to_csv(csv_path, index=False)
        with open(meta_path, "w", encoding="utf-8") as handle:
            json.dump(self.to_meta(), handle, indent=2, ensure_ascii=False, default=str)
        return csv_path


def safe_dataset_name(name: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_\-]+", "_", name.strip()).strip("_")
    return safe[:60] or "dataset"


@dataclass
class DatasetStore:
    """Tracks the dataset currently selected in the GUI session."""

    current: LoadedDataset | None = None

    def set_current(self, dataset: LoadedDataset | None) -> None:
        self.current = dataset


# ---------------------------------------------------------------------------
# NASA loading
# ---------------------------------------------------------------------------
def _empty_to_none(value: Any) -> Any:
    if isinstance(value, float) and np.isnan(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def load_nasa_dataset(
    subset_id: str, split: str = "test", include_validation: bool = True
) -> LoadedDataset:
    """Load a NASA C-MAPSS subset split into the unified representation."""
    subset = NASA_SUBSETS[subset_id]
    frame = nasa_loader.load_nasa_split(subset_id, split)
    channels = [
        ChannelSpec(
            column=spec["column"], key=spec["symbol"], label=spec["label"],
            unit=spec["unit"], description=spec["description"], symbol=spec["symbol"],
        )
        for spec in nasa_loader.nasa_channel_specs()
    ]
    validation = None
    if include_validation:
        validation = nasa_loader.validate_nasa_frame(frame, name=f"{subset_id} {split}")
        validation.issues = [i for i in validation.issues if i.code not in ("OK",)]
        validation.add("INFO", "OK", "dataset passed structural validation")

    summary = nasa_loader.dataset_summary(frame)
    available: dict[str, str | None] = {
        "temperature": "s2 (T24), s3 (T30), s4 (T50)",
        "pressure": "s7 (P30), s11 (Ps30)",
        "rpm": "s8 (Nf), s9 (Nc)",
        "fuel_flow": None,
        "thrust": None,
        "vibration": None,
        "engine_speed": "s13 (NRf, corrected fan speed)",
        "altitude": None,
        "mach": None,
        "oil_temperature": None,
        "oil_pressure": None,
    }
    meta = {
        "subset_id": subset_id,
        "split": split,
        "conditions": subset.conditions,
        "fault_modes": subset.fault_modes,
        "description": subset.description,
        "summary": summary,
        "units_note": "Values are stored in the units published by NASA (deg R, psia, rpm, pps/psi, lbm/s).",
        "reference": "A. Saxena, K. Goebel, D. Simon, N. Eklund, PHM08 (2008), Damage Propagation Modeling for Aircraft Engine Run-to-Failure Simulation.",
    }
    name = f"NASA C-MAPSS {subset_id} ({split})"
    return LoadedDataset(
        name=name,
        kind=DatasetKind.NASA_CMAPSS,
        df=frame,
        channels=channels,
        engine_column="engine_id",
        cycle_column="cycle",
        rul_column="rul" if "rul" in frame.columns else None,
        rul_is_ground_truth="rul" in frame.columns,
        source_path=str(subset.train_path if split == "train" else subset.test_path),
        meta=meta,
        validation=validation,
        available_parameters=available,
        subset_id=subset_id,
    )


# ---------------------------------------------------------------------------
# Custom dataset loading
# ---------------------------------------------------------------------------
def build_custom_dataset(
    raw: RawTable,
    mapping: MappingSpec,
    name: str | None = None,
    mapper: SensorMapper | None = None,
) -> LoadedDataset:
    """Validate, unit-convert and normalise a user-uploaded dataset."""
    mapper = mapper or SensorMapper()
    problems = mapper.validate_mapping(mapping, raw.columns)
    if problems:
        raise CustomDataError("mapping is not valid: " + "; ".join(problems))

    src = raw.frame.copy()
    dataset_name = name or Path(raw.source_path).stem
    meta: dict[str, Any] = dict(raw.meta)
    meta["units_note"] = "Custom parameters are converted to canonical SI units."
    meta["original_columns"] = [str(c) for c in src.columns]
    meta["cycle_generated"] = False

    # ---- validation on raw (unconverted) values --------------------------
    engine_col = mapping.structural.get("engine_id")
    cycle_col = mapping.structural.get("cycle")
    rul_col = mapping.structural.get("rul")
    raw_numeric = [m.column for m in mapping.parameters.values()]
    labels = {m.column: mapper.parameter_label(k) for k, m in mapping.parameters.items()}
    units = {m.column: m.unit for k, m in mapping.parameters.items()}
    # validate on a temporary copy with engine/cycle role columns renamed
    temp = src.copy()
    rename: dict[str, str] = {}
    if engine_col:
        rename[engine_col] = "__engine_id"
    if cycle_col:
        rename[cycle_col] = "__cycle"
    temp = temp.rename(columns=rename)
    validation = validate_table(
        temp,
        numeric_columns=raw_numeric + (["__cycle"] if cycle_col else []),
        labels={**labels, "__cycle": "Cycle"},
        units={**units, "__cycle": "-"},
        engine_column="__engine_id" if engine_col else None,
        cycle_column="__cycle" if cycle_col else None,
        dataset_name=dataset_name,
        kind="Custom upload",
    )
    if not mapping.parameters:
        raise CustomDataError("no measurement parameters mapped")

    # ---- normalised frame -------------------------------------------------
    out = pd.DataFrame(index=src.index)
    if engine_col:
        engine_values = src[engine_col]
        # numeric engine ids stay numeric, others become strings
        as_num = pd.to_numeric(engine_values, errors="coerce")
        out["engine_id"] = as_num if as_num.notna().all() else engine_values.astype(str)
    else:
        out["engine_id"] = 1
        meta["engine_id_generated"] = True
        validation.add("INFO", "ENGINE_ID_GENERATED", "no engine identifier mapped: all rows treated as one engine")

    if cycle_col:
        cycle = pd.to_numeric(src[cycle_col], errors="coerce")
        if cycle.isna().any():
            n_bad = int(cycle.isna().sum())
            validation.add("WARNING", "CYCLE_COERCED", f"{n_bad} rows with non-numeric cycle were assigned sequential indices")
            cycle = pd.Series(np.arange(1, len(src) + 1), index=src.index).where(cycle.isna(), cycle)
        out["cycle"] = cycle.astype(float)
        # make cycle integer-like when possible
        if np.allclose(out["cycle"] % 1, 0):
            out["cycle"] = out["cycle"].astype(int)
    else:
        out["cycle"] = np.arange(1, len(src) + 1)
        meta["cycle_generated"] = True
        validation.add("WARNING", "CYCLE_GENERATED", "no cycle column mapped: sequential cycle numbers were generated per engine")

    for key, entry in mapping.parameters.items():
        factor, offset = mapper.conversion(key, entry.unit)
        values = pd.to_numeric(src[entry.column], errors="coerce") * factor + offset
        out[key] = values.astype(float)

    channels = [
        ChannelSpec(column=key, key=key, label=mapper.parameter_label(key), unit=mapper.si_unit(key),
                    description=f"Uploaded as '{entry.column}' in '{entry.unit}', converted to {mapper.si_unit(key)}")
        for key, entry in mapping.parameters.items()
    ]

    if rul_col:
        rul_values = pd.to_numeric(src[rul_col], errors="coerce")
        if rul_values.notna().any():
            out["rul"] = rul_values.astype(float)
            meta["rul_note"] = "RUL labels are user-provided values and were not independently verified."
            if rul_values.isna().any():
                validation.add("WARNING", "RUL_INCOMPLETE", f"RUL column '{rul_col}' has {int(rul_values.isna().sum())} missing values")
        else:
            validation.add("WARNING", "RUL_IGNORED", f"column '{rul_col}' mapped as RUL contains no numeric values and was ignored")
            rul_col = None

    # ---- ordering / duplicates -------------------------------------------
    out = sort_time_series(out, "engine_id", "cycle")
    dup_mask = out.duplicated(subset=["engine_id", "cycle"], keep="first")
    n_dup = int(dup_mask.sum())
    if n_dup:
        out = out[~dup_mask].reset_index(drop=True)
        meta["duplicate_engine_cycle_rows_removed"] = n_dup
        validation.add("WARNING", "DUPLICATES_REMOVED", f"{n_dup} duplicate engine/cycle rows were removed (first kept)")

    # ---- drop rows where every mapped measurement is missing -------------
    param_keys = [key for key in mapping.parameters]
    all_missing = out[param_keys].isna().all(axis=1) if param_keys else pd.Series(False, index=out.index)
    n_dropped = int(all_missing.sum())
    if n_dropped:
        out = out[~all_missing].reset_index(drop=True)
        validation.add("INFO", "EMPTY_ROWS_REMOVED", f"{n_dropped} rows with no numeric measurement values were removed")
    meta["rows_after_normalisation"] = int(len(out))
    meta["units_selected"] = {k: entry.unit for k, entry in mapping.parameters.items()}
    meta["columns_selected"] = {k: entry.column for k, entry in mapping.parameters.items()}

    available = {key: (key if key in mapping.parameters else None) for key in mapper.parameters_list()}
    missing = [key for key, value in available.items() if value is None]

    if out.empty:
        raise CustomDataError("no valid rows remain after normalisation")

    return LoadedDataset(
        name=dataset_name,
        kind=DatasetKind.CUSTOM,
        df=out,
        channels=channels,
        engine_column="engine_id",
        cycle_column="cycle",
        rul_column="rul" if rul_col and "rul" in out.columns else None,
        rul_is_ground_truth=bool(rul_col and "rul" in out.columns),
        source_path=raw.source_path,
        meta=meta,
        validation=validation,
        available_parameters=available,
        mapping=mapping,
    )


def load_processed(name_or_path: str | Path) -> LoadedDataset:
    """Reload a dataset previously saved by :meth:`LoadedDataset.save_processed`."""
    path = Path(name_or_path)
    if path.name.endswith(".meta.json"):
        csv_path = path.with_name(path.name[: -len(".meta.json")] + ".csv")
        meta_path = path
    elif path.suffix.lower() == ".json":
        meta_path = path
        csv_path = path.with_suffix(".csv")
    else:
        stem = path.stem if path.suffix.lower() == ".csv" else path.name
        csv_path = PROCESSED_DATA_DIR / f"{stem}.csv"
        meta_path = PROCESSED_DATA_DIR / f"{stem}.meta.json"
    if not csv_path.exists() or not meta_path.exists():
        raise FileNotFoundError(f"processed dataset not found: {csv_path.name}")
    with open(meta_path, "r", encoding="utf-8") as handle:
        meta = json.load(handle)
    frame = pd.read_csv(csv_path)
    channels = [ChannelSpec.from_dict(c) for c in meta.get("channels", [])]
    validation_payload = meta.get("validation")
    validation = None
    if validation_payload:
        from dataclasses import fields as _dc_fields

        from data_engine.data_validator import ValidationIssue

        allowed = {f.name for f in _dc_fields(ValidationReport)}
        validation = ValidationReport(**{k: v for k, v in validation_payload.items() if k in allowed})
        validation.issues = [ValidationIssue(**i) for i in validation_payload.get("issues", [])]
    mapping = MappingSpec.from_dict(meta["mapping"]) if meta.get("mapping") else None
    return LoadedDataset(
        name=meta.get("name", csv_path.stem),
        kind=DatasetKind(meta.get("kind", DatasetKind.CUSTOM.value)),
        df=frame,
        channels=channels,
        engine_column=meta.get("engine_column", "engine_id"),
        cycle_column=meta.get("cycle_column"),
        rul_column=meta.get("rul_column"),
        rul_is_ground_truth=bool(meta.get("rul_is_ground_truth", False)),
        source_path=meta.get("source_path", ""),
        meta=meta.get("meta", {}),
        validation=validation,
        available_parameters=meta.get("available_parameters", {}),
        mapping=mapping,
        subset_id=meta.get("subset_id"),
    )


def list_processed_datasets() -> list[str]:
    if not PROCESSED_DATA_DIR.exists():
        return []
    suffix = ".meta.json"
    return sorted(p.name[: -len(suffix)] for p in PROCESSED_DATA_DIR.glob(f"*{suffix}"))


def synthetic_sample_dataset() -> LoadedDataset | None:
    """Load the bundled synthetic demo upload dataset if it has been generated."""
    path = PROCESSED_DATA_DIR / "sample_custom_turbofan.meta.json"
    if path.exists():
        try:
            return load_processed(path)
        except Exception:  # noqa: BLE001
            return None
    return None
