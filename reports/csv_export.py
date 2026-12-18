"""CSV and Excel export helpers (tabular data + full report workbook)."""
from __future__ import annotations

import csv
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from config.settings import APP_FULL_NAME, APP_NAME, APP_VERSION, COLORS


def format_cell(value: Any) -> str:
    """Human-readable cell text used by CSV/Excel/PDF exports."""
    if value is None:
        return "NOT AVAILABLE"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return "NOT AVAILABLE"
        magnitude = abs(value)
        if magnitude >= 1000:
            return f"{value:,.1f}"
        if magnitude >= 10:
            return f"{value:.2f}"
        if magnitude >= 0.01:
            return f"{value:.4f}".rstrip("0").rstrip(".")
        if value == 0:
            return "0"
        return f"{value:.5g}"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def safe_filename(name: str, default: str = "report") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_\-\.]+", "_", name.strip()).strip("._")
    return cleaned[:80] or default


def sanitize_sheet_name(name: str) -> str:
    clean = re.sub(r"[\[\]:*?/\\]", "_", name).strip() or "Sheet"
    return clean[:31]


def export_rows_csv(rows: Iterable[dict[str, Any]], path: str | Path, columns: list[tuple[str, str]] | None = None) -> Path:
    """Write a list of dicts to CSV. ``columns`` = [(key, header), ...]."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = list(rows)
    if columns is None:
        keys: list[str] = []
        for row in rows:
            for key in row:
                if key not in keys:
                    keys.append(key)
        columns = [(k, k) for k in keys]
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.writer(handle)
        writer.writerow([header for _, header in columns])
        for row in rows:
            writer.writerow([format_cell(row.get(key)) for key, _ in columns])
    return path


def export_dataframe_csv(df: pd.DataFrame, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return path


def _style_header_row(ws, row_idx: int, ncols: int) -> None:
    fill = PatternFill("solid", fgColor="1F3A5F")
    font = Font(bold=True, color="FFFFFF")
    thin = Side(style="thin", color="C9D3E0")
    for col in range(1, max(ncols, 1) + 1):
        cell = ws.cell(row=row_idx, column=col)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = Border(bottom=thin)


def export_dataframe_excel(df: pd.DataFrame, path: str | Path, sheet_name: str = "Data", title: str | None = None) -> Path:
    """Export one DataFrame to a styled .xlsx workbook."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sanitize_sheet_name(sheet_name)
    start = 1
    if title:
        ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=12)
        start = 3
    for j, column in enumerate(df.columns, start=1):
        ws.cell(row=start, column=j, value=str(column))
    _style_header_row(ws, start, len(df.columns))
    for i, (_, row) in enumerate(df.iterrows(), start=start + 1):
        for j, column in enumerate(df.columns, start=1):
            value = row[column]
            if hasattr(value, "item"):
                try:
                    value = value.item()
                except (ValueError, AttributeError):
                    value = str(value)
            if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                value = None
            ws.cell(row=i, column=j, value=value)
    for j, column in enumerate(df.columns, start=1):
        width = max(12, min(48, int(max([len(str(column))] + [len(str(v)) for v in df[column].head(200)]) * 1.15) + 2))
        ws.column_dimensions[get_column_letter(j)].width = width
    ws.freeze_panes = ws.cell(row=start + 1, column=1) if df.shape[0] else None
    wb.save(path)
    return path


def export_tables_excel(sheets: dict[str, pd.DataFrame | list[dict[str, Any]]], path: str | Path) -> Path:
    """Export several named tables into one workbook (one sheet each)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "Contents"
    sheets = dict(sheets)
    for idx, (name, data) in enumerate(sheets.items(), start=1):
        frame = data if isinstance(data, pd.DataFrame) else pd.DataFrame(list(data))
        ws = wb.create_sheet(sanitize_sheet_name(f"{idx:02d} {name}"))
        ws.cell(row=1, column=1, value=name).font = Font(bold=True, size=12)
        for j, column in enumerate(frame.columns, start=1):
            ws.cell(row=3, column=j, value=str(column))
        _style_header_row(ws, 3, len(frame.columns))
        for i, (_, row) in enumerate(frame.iterrows(), start=4):
            for j, column in enumerate(frame.columns, start=1):
                value = row[column]
                if hasattr(value, "item"):
                    try:
                        value = value.item()
                    except (ValueError, AttributeError):
                        value = str(value)
                if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                    value = None
                ws.cell(row=i, column=j, value=value)
        for j, column in enumerate(frame.columns, start=1):
            sample = [len(str(v)) for v in frame[column].head(200)] or [10]
            ws.column_dimensions[get_column_letter(j)].width = max(12, min(48, int(max([len(str(column))] + sample) * 1.1) + 2))
        link = ws0.cell(row=idx + 2, column=1, value=ws.title)
        link.hyperlink = f"#'{ws.title}'!A1"
        link.font = Font(color="1F4E9E", underline="single")
    ws0["A1"] = "AERO-TWIN AI export"
    ws0["A1"].font = Font(bold=True, size=13)
    ws0["A2"] = f"Generated {datetime.now().isoformat(timespec='seconds')} - see sheet links below"
    ws0.column_dimensions["A"].width = 60
    wb.save(path)
    return path
