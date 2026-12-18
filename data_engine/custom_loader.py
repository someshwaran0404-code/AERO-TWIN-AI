"""Universal file reader for user-uploaded engine datasets (CSV/TXT/XLSX/JSON)."""
from __future__ import annotations

import csv
import io
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd


class CustomDataError(ValueError):
    """Raised when a user-uploaded file cannot be interpreted as a table."""


@dataclass
class RawTable:
    """Raw, unmodified table read from a user file plus import metadata."""

    frame: pd.DataFrame
    source_path: str
    file_type: str
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def columns(self) -> list[str]:
        return [str(c) for c in self.frame.columns]

    def column_profile(self) -> list[dict[str, Any]]:
        """Classify each column as numeric / categorical / datetime-ish."""
        profile: list[dict[str, Any]] = []
        for column in self.frame.columns:
            series = self.frame[column]
            numeric = pd.to_numeric(series, errors="coerce")
            non_null = series.notna().sum()
            numeric_fraction = float(numeric.notna().sum() / non_null) if non_null else 0.0
            kind = "numeric" if numeric_fraction >= 0.95 else "categorical"
            prof: dict[str, Any] = {
                "column": str(column),
                "dtype": str(series.dtype),
                "kind": kind,
                "n_unique": int(series.nunique(dropna=True)),
                "missing": int(series.isna().sum()),
                "numeric_fraction": round(numeric_fraction, 4),
            }
            if kind == "numeric":
                prof["min"] = float(numeric.min()) if numeric.notna().any() else None
                prof["max"] = float(numeric.max()) if numeric.notna().any() else None
            else:
                prof["examples"] = [str(v) for v in series.dropna().unique()[:3]]
            profile.append(prof)
        return profile


SUPPORTED_EXTENSIONS = {".csv", ".txt", ".tsv", ".dat", ".xlsx", ".xlsm", ".xls", ".json"}


def _clean_columns(frame: pd.DataFrame) -> pd.DataFrame:
    frame = frame.copy()
    original = [str(c) for c in frame.columns]
    cleaned: list[str] = []
    seen: dict[str, int] = {}
    for name in original:
        clean = name.strip().strip('"').strip("'")
        if not clean or clean.lower().startswith("unnamed:"):
            clean = clean or "column"
        if clean in seen:
            seen[clean] += 1
            clean = f"{clean}_{seen[clean]}"
        else:
            seen[clean] = 0
        cleaned.append(clean)
    frame.columns = cleaned
    return frame


def _read_delimited_text(text: str, file_type: str) -> tuple[pd.DataFrame, str]:
    """Try whitespace / sniffed delimiters and pick the most plausible table."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise CustomDataError("the file is empty")
    sample = "\n".join(lines[:30])

    candidates: list[tuple[str, str]] = []
    if file_type == ".txt":
        candidates.append(("whitespace", r"\s+"))
        candidates.append(("tab", "\t"))
    else:
        candidates.append(("comma", ","))
        candidates.append(("semicolon", ";"))
        candidates.append(("tab", "\t"))
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
        candidates.insert(0, (f"sniffed '{dialect.delimiter}'", dialect.delimiter))
    except csv.Error:
        pass
    candidates.append(("whitespace", r"\s+"))

    best: tuple[int, int, pd.DataFrame, str] | None = None
    tried: set[str] = set()
    for label, sep in candidates:
        if sep in tried:
            continue
        tried.add(sep)
        try:
            frame = pd.read_csv(
                io.StringIO(text), sep=sep, engine="python", header=0,
                skipinitialspace=True, on_bad_lines="skip",
            )
        except Exception:  # noqa: BLE001 - parser errors simply eliminate a candidate
            continue
        frame = frame.dropna(axis=1, how="all")
        if frame.shape[1] < 2 and sep != r"\s+":
            continue
        # score: prefer more columns, then more rows
        score = (frame.shape[1], frame.shape[0])
        if best is None or score > (best[0], best[1]):
            best = (frame.shape[1], frame.shape[0], frame, label)
    if best is None:
        raise CustomDataError(
            "could not parse the text file as a delimited table (expected CSV, TSV or whitespace-delimited)"
        )
    _, _, frame, label = best
    return _clean_columns(frame), label


def _read_json(text: str) -> pd.DataFrame:
    try:
        payload: Any = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CustomDataError(f"invalid JSON: {exc}") from exc

    if isinstance(payload, dict):
        # Accept {"columns": [...], "rows": [[...]]} or {"data": [...]} wrappers.
        if "columns" in payload and "rows" in payload:
            return _clean_columns(pd.DataFrame(payload["rows"], columns=payload["columns"]))
        for key in ("data", "records", "rows", "engines", "measurements"):
            if key in payload and isinstance(payload[key], list):
                payload = payload[key]
                break
        else:
            # single record -> one-row frame
            payload = [payload]
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list) or not payload:
        raise CustomDataError("JSON must contain a non-empty list of records")
    try:
        frame = pd.json_normalize(payload)
    except Exception as exc:  # noqa: BLE001
        raise CustomDataError(f"JSON records could not be flattened into a table: {exc}") from exc
    return _clean_columns(frame)


def load_custom_file(path: str | Path) -> RawTable:
    """Read a user dataset file into a raw table without modifying values."""
    path = Path(path)
    if not path.exists():
        raise CustomDataError(f"file not found: {path}")
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise CustomDataError(
            f"unsupported file type '{suffix}'. Supported: CSV, TXT, TSV, XLSX, XLSM, XLS, JSON"
        )
    meta: dict[str, Any] = {"file_name": path.name, "file_size_bytes": path.stat().st_size}
    try:
        if suffix in (".xlsx", ".xlsm", ".xls"):
            if suffix == ".xls":
                try:
                    frame = pd.read_excel(path, sheet_name=0)
                except ImportError as exc:
                    raise CustomDataError(
                        "legacy .xls files require the optional 'xlrd' package; please save as .xlsx"
                    ) from exc
            else:
                frame = pd.read_excel(path, sheet_name=0, engine="openpyxl")
            meta["sheet"] = 0
            frame = _clean_columns(frame)
            meta["parser"] = "excel (openpyxl)"
        else:
            raw = path.read_bytes()
            if not raw:
                raise CustomDataError("the file is empty")
            text = None
            for encoding in ("utf-8-sig", "utf-16", "latin-1"):
                try:
                    text = raw.decode(encoding)
                    meta["encoding"] = encoding
                    break
                except (UnicodeDecodeError, UnicodeError):
                    continue
            if text is None:
                raise CustomDataError("could not decode the file with UTF-8, UTF-16 or Latin-1")
            if suffix == ".json":
                frame = _read_json(text)
                meta["parser"] = "json"
            else:
                frame, label = _read_delimited_text(text, suffix)
                meta["parser"] = f"delimited text ({label})"
        frame = frame.dropna(axis=0, how="all").reset_index(drop=True)
    except CustomDataError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise CustomDataError(f"failed to read '{path.name}': {exc}") from exc

    if frame.empty or frame.shape[1] == 0:
        raise CustomDataError("the dataset contains no rows or no columns")
    meta["n_rows"] = int(frame.shape[0])
    meta["n_columns"] = int(frame.shape[1])
    return RawTable(frame=frame, source_path=str(path), file_type=suffix, meta=meta)
