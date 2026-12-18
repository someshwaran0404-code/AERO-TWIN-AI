"""Dataset validation: missing values, duplicates, ranges, outliers, engine grouping."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd


@dataclass
class ValidationIssue:
    level: str      # INFO / WARNING / ERROR
    code: str
    message: str


@dataclass
class ValidationReport:
    dataset_name: str = ""
    kind: str = ""
    n_rows: int = 0
    n_columns: int = 0
    n_engines: int = 0
    engine_ids: list[Any] = field(default_factory=list)
    missing_cells: int = 0
    missing_by_column: dict[str, int] = field(default_factory=dict)
    duplicate_rows: int = 0
    duplicate_engine_cycle: int = 0
    non_numeric_by_column: dict[str, int] = field(default_factory=dict)
    constant_columns: list[str] = field(default_factory=list)
    outlier_counts: dict[str, int] = field(default_factory=dict)
    extreme_outlier_counts: dict[str, int] = field(default_factory=dict)
    range_violations: dict[str, int] = field(default_factory=dict)
    cycle_monotonic: bool | None = None
    max_cycle_gap: int | None = None
    statistics: list[dict[str, Any]] = field(default_factory=list)
    issues: list[ValidationIssue] = field(default_factory=list)

    # ---------------------------------------------------------------- status
    @property
    def errors(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.level == "ERROR"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [i for i in self.issues if i.level == "WARNING"]

    @property
    def passed(self) -> bool:
        return len(self.errors) == 0

    @property
    def status(self) -> str:
        if self.errors:
            return "FAILED"
        if self.warnings:
            return "PASSED WITH WARNINGS"
        return "PASSED"

    def add(self, level: str, code: str, message: str) -> None:
        self.issues.append(ValidationIssue(level, code, message))

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_name": self.dataset_name,
            "kind": self.kind,
            "status": self.status,
            "passed": self.passed,
            "n_rows": self.n_rows,
            "n_columns": self.n_columns,
            "n_engines": self.n_engines,
            "missing_cells": self.missing_cells,
            "missing_by_column": self.missing_by_column,
            "duplicate_rows": self.duplicate_rows,
            "duplicate_engine_cycle": self.duplicate_engine_cycle,
            "non_numeric_by_column": self.non_numeric_by_column,
            "constant_columns": self.constant_columns,
            "outlier_counts": self.outlier_counts,
            "extreme_outlier_counts": self.extreme_outlier_counts,
            "range_violations": self.range_violations,
            "cycle_monotonic": self.cycle_monotonic,
            "max_cycle_gap": self.max_cycle_gap,
            "statistics": self.statistics,
            "issues": [{"level": i.level, "code": i.code, "message": i.message} for i in self.issues],
        }

    def summary_text(self, max_lines: int = 40) -> str:
        lines = [
            f"Dataset            : {self.dataset_name} ({self.kind})",
            f"Validation status  : {self.status}",
            f"Rows x columns     : {self.n_rows:,} x {self.n_columns}",
            f"Engines (units)    : {self.n_engines}",
            f"Missing cells      : {self.missing_cells}",
            f"Duplicate rows     : {self.duplicate_rows}",
            f"Duplicate eng/cycle: {self.duplicate_engine_cycle}",
            f"Constant columns   : {', '.join(self.constant_columns) if self.constant_columns else 'none'}",
            f"Columns with IQR outliers: {sum(1 for v in self.outlier_counts.values() if v > 0)}",
        ]
        if self.cycle_monotonic is not None:
            lines.append(
                f"Cycle strictly increasing per engine: {'yes' if self.cycle_monotonic else 'NO'}"
                + (f" (max gap {self.max_cycle_gap})" if self.max_cycle_gap is not None else "")
            )
        if self.issues:
            lines.append("")
            lines.append("Issues:")
            for issue in self.issues[:max_lines]:
                lines.append(f"  [{issue.level}] {issue.code}: {issue.message}")
            if len(self.issues) > max_lines:
                lines.append(f"  ... {len(self.issues) - max_lines} more")
        else:
            lines.append("")
            lines.append("Issues: none")
        return "\n".join(lines)


def _describe(series: pd.Series, column: str, label: str = "", unit: str = "") -> dict[str, Any]:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return {
            "column": column, "label": label or column, "unit": unit, "count": 0,
            "mean": None, "std": None, "min": None, "p25": None, "median": None,
            "p75": None, "max": None, "outliers_iqr": 0, "outliers_extreme": 0,
        }
    q1, median, q3 = values.quantile([0.25, 0.50, 0.75]).tolist()
    iqr = q3 - q1
    low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    ext_low, ext_high = q1 - 3.0 * iqr, q3 + 3.0 * iqr
    outliers = int(((values < low) | (values > high)).sum()) if iqr > 0 else 0
    extreme = int(((values < ext_low) | (values > ext_high)).sum()) if iqr > 0 else 0
    return {
        "column": column,
        "label": label or column,
        "unit": unit,
        "count": int(values.size),
        "mean": float(values.mean()),
        "std": float(values.std(ddof=1)) if values.size > 1 else 0.0,
        "min": float(values.min()),
        "p25": float(q1),
        "median": float(median),
        "p75": float(q3),
        "max": float(values.max()),
        "outliers_iqr": outliers,
        "outliers_extreme": extreme,
    }


def validate_table(
    df: pd.DataFrame,
    *,
    numeric_columns: list[str],
    labels: dict[str, str] | None = None,
    units: dict[str, str] | None = None,
    ranges: dict[str, tuple[float, float]] | None = None,
    engine_column: str | None = None,
    cycle_column: str | None = None,
    dataset_name: str = "dataset",
    kind: str = "",
) -> ValidationReport:
    """Run the full validation battery on a tabular engine dataset."""
    labels = labels or {}
    units = units or {}
    ranges = ranges or {}
    report = ValidationReport(dataset_name=dataset_name, kind=kind, n_rows=int(df.shape[0]), n_columns=int(df.shape[1]))

    if df.empty:
        report.add("ERROR", "EMPTY_DATASET", "dataset contains no rows")
        return report

    # ---- engine grouping -------------------------------------------------
    if engine_column and engine_column in df.columns:
        engines = df[engine_column].dropna().unique().tolist()
        report.engine_ids = engines
        report.n_engines = len(engines)
        if report.n_engines == 0:
            report.add("ERROR", "NO_ENGINES", "engine identifier column contains no values")
        if cycle_column and cycle_column in df.columns:
            dup_mask = df.duplicated(subset=[engine_column, cycle_column], keep=False)
            report.duplicate_engine_cycle = int(dup_mask.sum())
            if report.duplicate_engine_cycle:
                report.add(
                    "WARNING", "DUPLICATE_ENGINE_CYCLE",
                    f"{report.duplicate_engine_cycle} rows share the same engine/cycle pair",
                )
            monotonic = True
            max_gap = 0
            for _, group in df.groupby(engine_column, sort=False):
                cyc = pd.to_numeric(group[cycle_column], errors="coerce").dropna()
                if len(cyc) > 1:
                    diffs = cyc.diff().dropna()
                    if (diffs <= 0).any():
                        monotonic = False
                    gaps = (diffs[diffs > 0] - 1)
                    if not gaps.empty:
                        max_gap = max(max_gap, int(gaps.max()))
            report.cycle_monotonic = monotonic
            report.max_cycle_gap = max_gap
            if not monotonic:
                report.add(
                    "WARNING", "CYCLE_NOT_MONOTONIC",
                    "cycle values are not strictly increasing within every engine (will be sorted for analysis)",
                )
            if max_gap > 5:
                report.add("INFO", "CYCLE_GAPS", f"cycle gaps up to {max_gap} cycles found between consecutive records")
    elif engine_column:
        report.add("ERROR", "MISSING_ENGINE_COLUMN", f"engine column '{engine_column}' not found in dataset")

    if cycle_column and cycle_column not in df.columns:
        report.add("ERROR", "MISSING_CYCLE_COLUMN", f"cycle column '{cycle_column}' not found in dataset")
    if not cycle_column:
        report.add("WARNING", "NO_CYCLE_COLUMN", "no cycle/time column identified: only static analysis is possible")

    # ---- missing values --------------------------------------------------
    missing_by_column = {str(c): int(df[c].isna().sum()) for c in df.columns if int(df[c].isna().sum()) > 0}
    report.missing_by_column = missing_by_column
    report.missing_cells = int(df.isna().sum().sum())
    if report.missing_cells:
        share = report.missing_cells / max(df.shape[0] * df.shape[1], 1) * 100.0
        level = "WARNING" if share < 20.0 else "ERROR"
        report.add(level, "MISSING_VALUES", f"{report.missing_cells} missing cells ({share:.2f} % of table)")
        for column, count in missing_by_column.items():
            if count / max(df.shape[0], 1) > 0.5:
                report.add("ERROR", "COLUMN_MOSTLY_MISSING", f"column '{column}' is more than 50 % missing ({count} cells)")

    # ---- duplicate rows --------------------------------------------------
    report.duplicate_rows = int(df.duplicated().sum())
    if report.duplicate_rows:
        report.add("WARNING", "DUPLICATE_ROWS", f"{report.duplicate_rows} fully duplicated rows")

    # ---- numeric columns: coercion, constants, outliers, ranges ----------
    for column in numeric_columns:
        if column not in df.columns:
            report.add("ERROR", "MISSING_COLUMN", f"mapped column '{column}' not found in dataset")
            continue
        raw = df[column]
        coerced = pd.to_numeric(raw, errors="coerce")
        non_numeric = int((raw.notna() & coerced.isna()).sum())
        if non_numeric:
            report.non_numeric_by_column[str(column)] = non_numeric
        numeric = coerced.dropna()
        if numeric.empty:
            report.add("ERROR", "NO_NUMERIC_DATA", f"column '{column}' has no numeric values")
            stat = _describe(raw, str(column), labels.get(column, column), units.get(column, ""))
        else:
            stat = _describe(raw, str(column), labels.get(column, column), units.get(column, ""))
            if non_numeric / max(len(raw.dropna()), 1) > 0.5:
                report.add(
                    "ERROR", "MOSTLY_NON_NUMERIC",
                    f"column '{column}' contains {non_numeric} non-numeric values",
                )
            elif non_numeric:
                report.add(
                    "INFO", "NON_NUMERIC_VALUES",
                    f"column '{column}' contains {non_numeric} non-numeric values (treated as missing)",
                )
            if len(numeric) > 1 and numeric.std(ddof=1) == 0.0:
                if str(column) not in report.constant_columns:
                    report.constant_columns.append(str(column))
            if stat["outliers_iqr"]:
                report.outlier_counts[str(column)] = int(stat["outliers_iqr"])
                report.extreme_outlier_counts[str(column)] = int(stat["outliers_extreme"])
            if column in ranges:
                lo, hi = ranges[column]
                violations = int(((numeric < lo) | (numeric > hi)).sum())
                if violations:
                    report.range_violations[str(column)] = violations
                    report.add(
                        "WARNING", "RANGE_VIOLATION",
                        f"column '{column}': {violations} values outside the plausible range [{lo:g}, {hi:g}]",
                    )
        report.statistics.append(stat)

    if report.constant_columns:
        report.add(
            "INFO", "CONSTANT_COLUMNS",
            f"{len(report.constant_columns)} numeric columns are constant: {', '.join(report.constant_columns)}",
        )
    n_outlier_columns = len(report.outlier_counts)
    if n_outlier_columns:
        report.add(
            "INFO", "OUTLIERS",
            f"{n_outlier_columns} numeric columns contain IQR outliers (reported, not removed)",
        )

    if not report.errors and not any(i.code == "NO_CYCLE_COLUMN" for i in report.issues):
        report.add("INFO", "OK", "dataset passed structural validation")
    return report
