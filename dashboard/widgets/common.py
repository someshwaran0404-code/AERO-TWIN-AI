"""Reusable light-theme widgets for the AERO-TWIN AI dashboard."""
from __future__ import annotations

import math
from typing import Any, Callable, Iterable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dashboard.theme import PALETTE, STATUS_COLORS, STATUS_SOFT


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def fmt_value(value: Any, digits: int | None = None) -> str:
    """Compact human-readable text for tables and labels."""
    if value is None:
        return "NOT AVAILABLE"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int,)) and not isinstance(value, bool):
        return f"{value:,}"
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return "NOT AVAILABLE"
        if digits is not None:
            return f"{value:,.{digits}f}"
        magnitude = abs(value)
        if magnitude >= 10000:
            return f"{value:,.0f}"
        if magnitude >= 1000:
            return f"{value:,.1f}"
        if magnitude >= 100:
            return f"{value:.1f}"
        if magnitude >= 1:
            return f"{value:.2f}"
        if magnitude == 0:
            return "0"
        return f"{value:.4g}"
    return str(value)


# ---------------------------------------------------------------------------
# Buttons
# ---------------------------------------------------------------------------
def make_button(text: str, kind: str = "secondary", tooltip: str | None = None, slot=None) -> QPushButton:
    """Create a styled push button.

    kind: primary | blue | secondary | ghost | danger | warn | chip
    """
    button = QPushButton(text)
    object_names = {
        "primary": "primaryBtn", "blue": "blueBtn", "danger": "dangerBtn",
        "warn": "warnBtn", "ghost": "ghostBtn", "chip": "chipBtn",
    }
    if kind in object_names:
        button.setObjectName(object_names[kind])
    if tooltip:
        button.setToolTip(tooltip)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if slot is not None:
        button.clicked.connect(slot)
    return button


# ---------------------------------------------------------------------------
# Chips / badges
# ---------------------------------------------------------------------------
class StatusChip(QLabel):
    """Rounded status pill (NORMAL / WARNING / CRITICAL / NOT AVAILABLE ...)."""

    def __init__(self, text: str = "NORMAL", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setMinimumWidth(70)
        self._text = ""
        self.set_status(text)

    def set_status(self, text: str) -> None:
        self._text = str(text)
        key = self._text.upper()
        color = STATUS_COLORS.get(key, PALETTE["muted"])
        soft = STATUS_SOFT.get(key, "#eef1f5")
        self.setText(self._text)
        self.setStyleSheet(
            f"background: {soft}; color: {color}; border: 1px solid {color}; border-radius: 11px;"
            "padding: 3px 11px; font-weight: 700; font-size: 11.5px;"
        )

    @property
    def status_text(self) -> str:
        return self._text


class ProvenanceTag(QLabel):
    """Small provenance chip showing MEASURED / CALCULATED / AI-PREDICTED / SIMULATED / NOT AVAILABLE."""

    KEYS = ("MEASURED", "CALCULATED", "AI-PREDICTED", "SIMULATED", "NOT AVAILABLE", "DATASET")

    def __init__(self, tag: str = "SIMULATED", parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.set_tag(tag)

    def set_tag(self, tag: str) -> None:
        upper = str(tag).upper()
        key = next((k for k in self.KEYS if k in upper), "DATASET")
        color = STATUS_COLORS.get(key, PALETTE["muted"])
        soft = STATUS_SOFT.get(key, "#eef1f5")
        display = tag if len(str(tag)) <= 22 else key
        self.setText(display)
        self.setToolTip(str(tag))
        self.setStyleSheet(
            f"background: {soft}; color: {color}; border-radius: 8px; padding: 2px 8px;"
            "font-size: 10.5px; font-weight: 700;"
        )


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------
class Card(QFrame):
    """White rounded card with an optional title row and a body layout."""

    def __init__(self, title: str | None = None, subtitle: str | None = None, parent=None, margins: tuple[int, int, int, int] = (16, 14, 16, 14)):
        super().__init__(parent)
        self.setObjectName("card")
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(*margins)
        self.root.setSpacing(8)
        self.header = QHBoxLayout()
        self.header.setSpacing(8)
        self._title_box = QVBoxLayout()
        self._title_box.setSpacing(1)
        self.title_label = QLabel(title or "")
        self.title_label.setObjectName("cardTitle")
        self.subtitle_label = QLabel(subtitle or "")
        self.subtitle_label.setObjectName("cardSubtitle")
        self.subtitle_label.setWordWrap(True)
        self._title_box.addWidget(self.title_label)
        if subtitle:
            self._title_box.addWidget(self.subtitle_label)
        self.header.addLayout(self._title_box, 1)
        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(6)
        self.header.addLayout(self.header_actions)
        self.root.addLayout(self.header)
        self.title_label.setVisible(bool(title))
        self.subtitle_label.setVisible(bool(subtitle))
        self.body = QVBoxLayout()
        self.body.setSpacing(8)
        self.root.addLayout(self.body)

    def set_title(self, title: str) -> None:
        self.title_label.setText(title)
        self.title_label.setVisible(bool(title))

    def set_subtitle(self, subtitle: str) -> None:
        self.subtitle_label.setText(subtitle)
        self.subtitle_label.setVisible(bool(subtitle))

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout, stretch: int = 0) -> None:
        self.body.addLayout(layout, stretch)

    def add_header_widget(self, widget: QWidget) -> QWidget:
        self.header_actions.addWidget(widget)
        return widget

    def add_header_button(self, text: str, kind: str = "secondary", slot=None, tooltip: str | None = None) -> QPushButton:
        button = make_button(text, kind, tooltip, slot)
        self.header_actions.addWidget(button)
        return button


class KpiCard(QFrame):
    """Compact KPI tile: label, big value, unit/subtitle and optional status chip."""

    def __init__(self, label: str, value: str = "-", unit: str = "", color: str | None = None, provenance: str | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self._color = color or PALETTE["text"]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.accent = QFrame()
        self.accent.setFixedSize(8, 8)
        self._paint_dot(self._color)
        self.label = QLabel(label)
        self.label.setObjectName("kpiLabel")
        top.addWidget(self.accent)
        top.addWidget(self.label, 1)
        self.prov_tag = ProvenanceTag(provenance) if provenance else None
        if self.prov_tag is not None:
            # compact pill so it fits beside the KPI label on narrow tiles
            self.prov_tag.setStyleSheet(self.prov_tag.styleSheet() + "font-size: 9.5px; padding: 1px 6px;")
            top.addWidget(self.prov_tag, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(top)
        self.value_label = QLabel(value)
        self.value_label.setObjectName("kpiValue")
        self.value_label.setStyleSheet(f"color: {self._color};")
        # Ignored horizontal policy lets KPI tiles shrink in narrow windows; the
        # font is reduced automatically for long values (see set_value).
        self.value_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.value_label.setMinimumWidth(0)
        self._fit_value_font(value)
        layout.addWidget(self.value_label)
        self.sub_label = QLabel(unit)
        self.sub_label.setObjectName("kpiSub")
        self.sub_label.setWordWrap(True)
        self.sub_label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.sub_label.setMinimumWidth(0)
        layout.addWidget(self.sub_label)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(132)

    def _paint_dot(self, color: str) -> None:
        self.accent.setStyleSheet(f"background: {color}; border-radius: 4px; border: none;")

    def _fit_value_font(self, value: str) -> None:
        length = len(str(value))
        if length <= 11:
            size = 25
        elif length <= 16:
            size = 21
        elif length <= 23:
            size = 17
        elif length <= 32:
            size = 14
        else:
            size = 12
        self.value_label.setStyleSheet(f"color: {self._color}; font-size: {size}px;")
        self.value_label.setToolTip(str(value))

    def set_value(self, value: str, sub: str | None = None, color: str | None = None) -> None:
        self.value_label.setText(value)
        self._fit_value_font(value)
        if sub is not None:
            self.sub_label.setText(sub)
            self.sub_label.setToolTip(sub)
        if color is not None:
            self._color = color
            self._fit_value_font(value)
            self._paint_dot(color)


class MetricChip(QFrame):
    """Small labelled value block used inside cards (e.g. 'T4 target 1680 K')."""

    def __init__(self, label: str, value: str = "-", parent=None):
        super().__init__(parent)
        self.setObjectName("subCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(1)
        self.label = QLabel(label)
        self.label.setObjectName("kpiLabel")
        self.value = QLabel(value)
        self.value.setStyleSheet("font-size: 15px; font-weight: 700;")
        layout.addWidget(self.label)
        layout.addWidget(self.value)

    def set_value(self, text: str) -> None:
        self.value.setText(text)


# ---------------------------------------------------------------------------
# Tables
# ---------------------------------------------------------------------------
class DataTable(QTableWidget):
    """Read-only table fed from a list of dicts or a list of row lists."""

    def __init__(self, parent=None, max_height: int | None = None, min_height: int = 0):
        super().__init__(parent)
        self._rows: list[dict[str, Any]] = []
        self._keys: list[str] = []
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setStretchLastSection(True)
        self.horizontalHeader().setHighlightSections(False)
        self.setShowGrid(False)
        self.setWordWrap(False)
        self.setMinimumHeight(min_height)
        if max_height:
            self.setMaximumHeight(max_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(
        self,
        rows: Iterable[dict[str, Any] | list[Any] | tuple[Any, ...]],
        columns: list[tuple[str, str]] | None = None,
        formatters: dict[str, Callable[[Any], str]] | None = None,
        stretch_columns: list[str] | None = None,
    ) -> None:
        rows = list(rows)
        formatters = formatters or {}
        if not rows:
            self.clear()
            self._rows = []
            self._keys = []
            if columns:
                self.setColumnCount(len(columns))
                self.setHorizontalHeaderLabels([title for _, title in columns])
                self.setRowCount(0)
            else:
                self.setRowCount(0)
                self.setColumnCount(0)
            return
        if columns is None:
            first = rows[0]
            if isinstance(first, dict):
                keys: list[str] = []
                for row in rows:
                    for key in row:
                        if key not in keys:
                            keys.append(key)
                columns = [(k, k) for k in keys]
            else:
                columns = [(str(i), f"Column {i + 1}") for i in range(len(first))]
        keys = [key for key, _ in columns]
        self._rows = []
        for row in rows:
            if isinstance(row, dict):
                self._rows.append({k: row.get(k) for k in keys})
            else:
                self._rows.append({k: (row[i] if i < len(row) else None) for i, k in enumerate(keys)})
        self._keys = keys
        self.setSortingEnabled(False)
        self.clear()
        self.setColumnCount(len(columns))
        self.setHorizontalHeaderLabels([title for _, title in columns])
        self.setRowCount(len(self._rows))
        for i, row in enumerate(self._rows):
            for j, key in enumerate(keys):
                value = row.get(key)
                formatter = formatters.get(key)
                if formatter is not None:
                    try:
                        text = formatter(value)
                    except Exception:  # noqa: BLE001
                        text = fmt_value(value)
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    text = fmt_value(value)
                else:
                    text = fmt_value(value)
                item = QTableWidgetItem(text)
                numeric = (
                    isinstance(value, (int, float)) and not isinstance(value, bool)
                    and not (isinstance(value, float) and math.isnan(value))
                )
                if numeric:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.setItem(i, j, item)
        header = self.horizontalHeader()
        stretch = set(stretch_columns or [keys[-1]])
        for j, key in enumerate(keys):
            mode = QHeaderView.ResizeMode.Stretch if key in stretch else QHeaderView.ResizeMode.ResizeToContents
            header.setSectionResizeMode(j, mode)
        header.setStretchLastSection(True)
        self.resizeRowsToContents()

    def selected_row(self) -> dict[str, Any] | None:
        rows = self.selectionModel().selectedRows() if self.selectionModel() else []
        if not rows:
            return None
        index = rows[0].row()
        return self._rows[index] if 0 <= index < len(self._rows) else None


# ---------------------------------------------------------------------------
# Form helpers
# ---------------------------------------------------------------------------
class LabeledSlider(QWidget):
    """Label + live value + horizontal slider with floating point scaling."""

    valueChanged = Signal(float)

    def __init__(self, label: str, minimum: float, maximum: float, value: float, decimals: int = 1, unit: str = "", parent=None, step: float | None = None):
        super().__init__(parent)
        self._decimals = int(decimals)
        self._factor = 10 ** self._decimals
        self._unit = unit
        self._emitting = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        top = QHBoxLayout()
        self.label = QLabel(label)
        self.label.setStyleSheet("font-weight: 600; font-size: 12.5px;")
        self.value_label = QLabel("")
        self.value_label.setStyleSheet(f"font-weight: 700; color: {PALETTE['accent_dark']};")
        self.value_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(self.label, 1)
        top.addWidget(self.value_label)
        layout.addLayout(top)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(int(round(minimum * self._factor)), int(round(maximum * self._factor)))
        if step is not None:
            self.slider.setSingleStep(max(1, int(round(step * self._factor))))
            self.slider.setPageStep(max(1, int(round(step * 10 * self._factor))))
        self.slider.setValue(int(round(value * self._factor)))
        self.slider.valueChanged.connect(self._on_slider)
        layout.addWidget(self.slider)
        self._update_label(self.value())

    def _update_label(self, value: float) -> None:
        text = f"{value:,.{self._decimals}f}"
        self.value_label.setText(f"{text} {self._unit}".strip())

    def _on_slider(self, raw: int) -> None:
        value = raw / self._factor
        self._update_label(value)
        if not self._emitting:
            self.valueChanged.emit(value)

    def value(self) -> float:
        return self.slider.value() / self._factor

    def set_value(self, value: float, emit: bool = False) -> None:
        clamped = min(max(value, self.slider.minimum() / self._factor), self.slider.maximum() / self._factor)
        self._emitting = not emit
        self.slider.setValue(int(round(clamped * self._factor)))
        self._emitting = False
        self._update_label(self.value())

    def set_range(self, minimum: float, maximum: float) -> None:
        self.slider.setRange(int(round(minimum * self._factor)), int(round(maximum * self._factor)))


def form_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet("font-weight: 600; font-size: 12.5px;")
    return label


def fit_combo(combo: QComboBox, min_chars: int = 8) -> QComboBox:
    """Stop long item texts from forcing the whole page layout to grow wider."""
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(int(min_chars))
    combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return combo


def combo_box(items: list[tuple[str, Any]] | list[str], current: Any = None) -> QComboBox:
    """Combo box from (label, data) pairs or plain strings."""
    combo = QComboBox()
    for item in items:
        if isinstance(item, tuple):
            combo.addItem(str(item[0]), item[1])
        else:
            combo.addItem(str(item), item)
    if current is not None:
        index = combo.findData(current)
        if index < 0:
            index = combo.findText(str(current))
        if index >= 0:
            combo.setCurrentIndex(index)
    return combo


def hline() -> QFrame:
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setStyleSheet(f"background: {PALETTE['border']}; max-height: 1px; border: none;")
    return line


def relax_wrapped_labels(root: QWidget) -> int:
    """Stop word-wrapped labels from absorbing free vertical space inside cards.

    A word-wrapped QLabel in a stretched layout otherwise grows to fill any
    spare height, pushing sibling tables/buttons down and leaving blank gaps.
    Capping the vertical policy at its size hint keeps text compact.
    """
    changed = 0
    for label in root.findChildren(QLabel):
        if not label.wordWrap() or label.parentWidget() is None:
            continue
        policy = label.sizePolicy()
        if policy.verticalPolicy() in (QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding):
            policy.setVerticalPolicy(QSizePolicy.Policy.Maximum)
            label.setSizePolicy(policy)
            changed += 1
    return changed


def clear_layout(layout) -> None:
    """Recursively remove and delete all widgets in a layout."""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()
        else:
            child = item.layout()
            if child is not None:
                clear_layout(child)


# ---------------------------------------------------------------------------
# Page base
# ---------------------------------------------------------------------------
class BasePage(QWidget):
    """Page scaffold: fixed header + scrollable card body on the light background."""

    def __init__(self, title: str, subtitle: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 10)
        root.setSpacing(10)
        self.header_widget = QWidget()
        header = QHBoxLayout(self.header_widget)
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(10)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("pageTitle")
        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("pageSubtitle")
        self.subtitle_label.setWordWrap(True)
        titles.addWidget(self.title_label)
        titles.addWidget(self.subtitle_label)
        header.addLayout(titles, 1)
        self.header_actions = QHBoxLayout()
        self.header_actions.setSpacing(8)
        header.addLayout(self.header_actions)
        root.addWidget(self.header_widget)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("pageScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._inner = QWidget()
        self._inner.setObjectName("pageScrollInner")
        self.body = QVBoxLayout(self._inner)
        self.body.setContentsMargins(0, 0, 6, 18)
        self.body.setSpacing(12)
        self.scroll.setWidget(self._inner)
        root.addWidget(self.scroll, 1)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        self.body.addWidget(widget, stretch)
        return widget

    def add_layout(self, layout, stretch: int = 0) -> None:
        self.body.addLayout(layout, stretch)

    def add_header_widget(self, widget: QWidget) -> QWidget:
        self.header_actions.addWidget(widget)
        return widget

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not getattr(self, "_labels_relaxed", False):
            self._labels_relaxed = True
            relax_wrapped_labels(self)

    # Convenience hooks overwritten by pages ---------------------------------
    def on_show(self) -> None:
        """Called whenever the page becomes the current page."""

    def refresh_from_state(self) -> None:
        """Called when the active dataset changes."""
