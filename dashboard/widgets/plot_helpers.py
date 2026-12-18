"""pyqtgraph plot helpers, rolling live plots and semicircular gauges (light theme)."""
from __future__ import annotations

import math
from collections import deque
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from dashboard.theme import PALETTE, SERIES_COLORS

pg.setConfigOptions(background=PALETTE["card"], foreground="#3b4d63", antialias=True)

AXIS_PEN = "#c9d5e2"
LABEL_COLOR = "#54677e"


def _style_plot(plot_widget: pg.PlotWidget, title: str = "", xlabel: str = "", ylabel: str = "", show_legend: bool = True, height: int | None = None):
    item = plot_widget.getPlotItem()
    item.showGrid(x=True, y=True, alpha=0.22)
    for name in ("left", "bottom"):
        axis = item.getAxis(name)
        axis.setPen(pg.mkPen(AXIS_PEN, width=1))
        axis.setTextPen(pg.mkPen(LABEL_COLOR))
        try:
            axis.setStyle(tickFont=QFont("Segoe UI", 8))
        except Exception:  # noqa: BLE001
            pass
    item.hideButtons()
    if title:
        item.setTitle(title, color=PALETTE["text"], size="10.5pt")
    if xlabel:
        item.setLabel("bottom", xlabel, color=LABEL_COLOR, **{"font-size": "9.5pt"})
    if ylabel:
        item.setLabel("left", ylabel, color=LABEL_COLOR, **{"font-size": "9.5pt"})
    legend = None
    if show_legend:
        legend = item.addLegend(offset=(8, 4))
        try:
            legend.setLabelTextColor(PALETTE["text"])
            legend.setBrush(pg.mkBrush(255, 255, 255, 210))
            legend.setPen(pg.mkPen(PALETTE["border"]))
        except Exception:  # noqa: BLE001
            pass
    plot_widget.setBackground(PALETTE["card"])
    if height:
        plot_widget.setMinimumHeight(height)
    return legend


class _PlotWidget(pg.PlotWidget):
    """PlotWidget whose size hint follows the requested height.

    pyqtgraph's default size hint (640 x 480) makes every card that holds a
    plot inflate and forces horizontal scrolling, so the hint is pinned to the
    height requested by the caller.  The widget can still grow (Expanding).
    """

    def __init__(self, *args, hint_height: int = 220, **kwargs):
        super().__init__(*args, **kwargs)
        self._hint_height = int(hint_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_hint_height(self, height: int) -> None:
        self._hint_height = int(height)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(300, max(self._hint_height, self.minimumHeight() if self.minimumHeight() > 0 else 0))


def make_plot(title: str = "", xlabel: str = "", ylabel: str = "", height: int = 220, show_legend: bool = True, parent=None) -> pg.PlotWidget:
    """Create a styled (empty) pyqtgraph plot widget."""
    plot = _PlotWidget(parent=parent, hint_height=height)
    plot.setMinimumHeight(height)
    _style_plot(plot, title=title, xlabel=xlabel, ylabel=ylabel, show_legend=show_legend, height=height)
    return plot


def plot_curve(plot: pg.PlotWidget, x, y, name: str, color: str | None = None, width: float = 2.0, dash: bool = False, fill: float | None = None):
    """Add a curve to an existing plot and return the PlotDataItem."""
    pen = pg.mkPen(color or SERIES_COLORS[0], width=width, style=Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)
    kwargs: dict[str, Any] = {"pen": pen, "name": name}
    if fill is not None:
        kwargs["fillLevel"] = fill
        fill_color = QColor(color or SERIES_COLORS[0])
        fill_color.setAlpha(26)
        kwargs["brush"] = pg.mkBrush(fill_color)
    return plot.plot(list(np.asarray(x, dtype=float)), list(np.asarray(y, dtype=float)), **kwargs)


class LivePlot(_PlotWidget):
    """Rolling time-series plot with multiple named series and thresholds."""

    def __init__(self, title: str = "", ylabel: str = "", xlabel: str = "Time [s]", height: int = 190, window_s: float = 60.0, show_legend: bool = True, parent=None, max_points: int = 8000):
        super().__init__(parent=parent, hint_height=height)
        self.setMinimumHeight(height)
        self._legend = _style_plot(self, title=title, xlabel=xlabel, ylabel=ylabel, show_legend=show_legend, height=height)
        self._series: dict[str, dict[str, Any]] = {}
        self._window_s = float(window_s)
        self._follow = True
        self._max_points = int(max_points)
        self._thresholds: list[pg.InfiniteLine] = []
        self.setMouseEnabled(x=False, y=False)
        self.setMenuEnabled(False)
        self.getPlotItem().setClipToView(True)

    # ---------------------------------------------------------------- series
    def add_series(self, key: str, name: str, color: str | None = None, width: float = 2.2, dash: bool = False, fill: float | None = None):
        color = color or SERIES_COLORS[len(self._series) % len(SERIES_COLORS)]
        pen = pg.mkPen(color, width=width, style=Qt.PenStyle.DashLine if dash else Qt.PenStyle.SolidLine)
        kwargs: dict[str, Any] = {"pen": pen}
        if self._legend is not None:
            kwargs["name"] = name
        if fill is not None:
            kwargs["fillLevel"] = fill
            fill_color = QColor(color)
            fill_color.setAlpha(26)
            kwargs["brush"] = pg.mkBrush(fill_color)
        item = self.plot([], [], **kwargs)
        self._series[key] = {
            "name": name, "color": color, "item": item,
            "x": deque(maxlen=self._max_points), "y": deque(maxlen=self._max_points),
        }
        return item

    def append(self, x: float, values: dict[str, float]) -> None:
        for key, value in values.items():
            series = self._series.get(key)
            if series is None:
                continue
            if value is None or (isinstance(value, float) and (math.isnan(value) or math.isinf(value))):
                continue
            series["x"].append(float(x))
            series["y"].append(float(value))
            series["item"].setData(np.fromiter(series["x"], dtype=float), np.fromiter(series["y"], dtype=float))
        if self._follow and self._series:
            any_series = next(iter(self._series.values()))
            if any_series["x"]:
                latest = max(s["x"][-1] for s in self._series.values() if s["x"]) if any(s["x"] for s in self._series.values()) else x
                self.setXRange(max(0.0, latest - self._window_s), max(self._window_s, latest), padding=0.0)

    def clear_data(self) -> None:
        for series in self._series.values():
            series["x"].clear()
            series["y"].clear()
            series["item"].setData([], [])

    def set_window(self, window_s: float) -> None:
        self._window_s = max(float(window_s), 1.0)

    @property
    def window(self) -> float:
        return self._window_s

    def series_data(self, key: str) -> tuple[list[float], list[float]]:
        series = self._series.get(key)
        if series is None:
            return [], []
        return list(series["x"]), list(series["y"])

    # ------------------------------------------------------------ thresholds
    def add_threshold(self, value: float, color: str = "#ef4444", text: str | None = None) -> None:
        kwargs: dict[str, Any] = {"angle": 0, "pen": pg.mkPen(color, width=1.3, style=Qt.PenStyle.DashLine), "movable": False}
        if text:
            kwargs["label"] = text
            # right-align the label just inside the right edge of the plot so it
            # is never clipped by the viewport
            kwargs["labelOpts"] = {
                "color": color, "position": 0.97, "anchors": [(1.0, 0.0), (1.0, 0.0)],
                "fill": (255, 255, 255, 0),
            }
        line = pg.InfiniteLine(pos=float(value), **kwargs)
        self.addItem(line)
        self._thresholds.append(line)

    def clear_thresholds(self) -> None:
        for line in self._thresholds:
            try:
                self.removeItem(line)
            except Exception:  # noqa: BLE001
                pass
        self._thresholds.clear()

    def set_y_range(self, low: float | None, high: float | None) -> None:
        self.setYRange(low, high, padding=0.05)


class GaugeWidget(QWidget):
    """Semicircular gauge in the style of the reference dashboard (e.g. Oil Pressure, Flow Rate)."""

    def __init__(
        self, title: str = "", unit: str = "", minimum: float = 0.0, maximum: float = 100.0,
        zones: list[tuple[float, float, str]] | None = None, decimals: int = 1, value: float = 0.0,
        parent=None,
    ):
        super().__init__(parent)
        self._title = title
        self._unit = unit
        self._min = float(minimum)
        self._max = float(maximum) if maximum != minimum else float(minimum) + 1.0
        self._zones = zones or [
            (0.0, 0.60, PALETTE["green"]), (0.60, 0.85, PALETTE["orange"]), (0.85, 1.0, PALETTE["red"]),
        ]
        self._decimals = int(decimals)
        self._value = float(value)
        self._display_fraction = self._fraction(self._value)
        self._needle_fraction = self._display_fraction
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._animate)
        self.setMinimumSize(QSize(168, 150))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(230, 175)

    def _fraction(self, value: float) -> float:
        return min(max((float(value) - self._min) / (self._max - self._min), 0.0), 1.0)

    @property
    def value(self) -> float:
        return self._value

    def set_value(self, value: float, animate: bool = True) -> None:
        self._value = float(value)
        target = self._fraction(self._value)
        if animate and self.isVisible():
            self._display_fraction = target
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._display_fraction = self._needle_fraction = target
            self.update()

    def _animate(self) -> None:
        delta = self._display_fraction - self._needle_fraction
        if abs(delta) < 0.004:
            self._needle_fraction = self._display_fraction
            self._timer.stop()
        else:
            self._needle_fraction += delta * 0.25
        self.update()

    def set_range(self, minimum: float, maximum: float) -> None:
        self._min = float(minimum)
        self._max = float(maximum) if maximum != minimum else float(minimum) + 1.0
        self._needle_fraction = self._display_fraction = self._fraction(self._value)
        self.update()

    def set_zones(self, zones: list[tuple[float, float, str]]) -> None:
        self._zones = list(zones)
        self.update()

    def set_title(self, title: str, unit: str | None = None) -> None:
        self._title = title
        if unit is not None:
            self._unit = unit
        self.update()

    def set_decimals(self, decimals: int) -> None:
        self._decimals = int(decimals)
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        # card background
        painter.setPen(QPen(QColor(PALETTE["border"]), 1.0))
        painter.setBrush(QColor(PALETTE["card"]))
        painter.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 14, 14)

        def font(px: float, weight=QFont.Weight.Normal) -> QFont:
            f = QFont()
            f.setPixelSize(max(8, int(px)))
            f.setWeight(weight)
            return f

        # title
        painter.setFont(font(12.5, QFont.Weight.DemiBold))
        painter.setPen(QColor(PALETTE["muted"]))
        painter.drawText(QRectF(14, 9, w - 28, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._title)

        radius = min(w * 0.36, h * 0.50)
        cx = w / 2.0
        cy = h * 0.80
        arc_rect = QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius)
        arc_width = max(9.0, radius * 0.17)

        # background track
        track_pen = QPen(QColor("#e6ecf2"), arc_width)
        track_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(arc_rect, 180 * 16, -180 * 16)

        # coloured zones
        zone_width = arc_width * 0.62
        for start_frac, end_frac, color in self._zones:
            pen = QPen(QColor(color), zone_width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(pen)
            painter.drawArc(arc_rect, int((180.0 - start_frac * 180.0) * 16), int(-(end_frac - start_frac) * 180.0 * 16))

        # tick labels (min / max)
        painter.setFont(font(10.0))
        painter.setPen(QColor(PALETTE["muted"]))
        painter.drawText(QRectF(cx - radius - 16, cy + 5, 46, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"{self._min:g}")
        painter.drawText(QRectF(cx + radius - 30, cy + 5, 46, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"{self._max:g}")

        # needle (drawn first; the value plate masks its centre)
        theta = math.radians(180.0 - self._needle_fraction * 180.0)
        inner = radius * 0.10
        outer = radius * 0.74
        x0, y0 = cx + inner * math.cos(theta), cy - inner * math.sin(theta)
        x1, y1 = cx + outer * math.cos(theta), cy - outer * math.sin(theta)
        needle_pen = QPen(QColor(PALETTE["text"]), max(2.2, radius * 0.045))
        needle_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(needle_pen)
        painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(PALETTE["text"]))
        painter.drawEllipse(QPointF(cx, cy), max(4.0, radius * 0.075), max(4.0, radius * 0.075))

        # value plate: white rounded panel over the needle pivot so the numeric
        # reading is always legible (no needle / text overlap)
        plate_w = radius * 1.22
        plate_h = radius * 0.46
        plate = QRectF(cx - plate_w / 2.0, cy - radius * 0.62, plate_w, plate_h)
        painter.setPen(QPen(QColor(PALETTE["border"]), 1.0))
        painter.setBrush(QColor(255, 255, 255, 240))
        painter.drawRoundedRect(plate, 9, 9)

        value_text = f"{self._value:,.{self._decimals}f}"
        value_px = min(max(15.0, radius * 0.34), 26.0)
        if len(value_text) > 6:
            value_px *= 0.82
        painter.setFont(font(value_px, QFont.Weight.Bold))
        painter.setPen(QColor(PALETTE["text"]))
        value_rect = QRectF(plate.left(), plate.top() + plate.height() * 0.06, plate.width(), plate.height() * 0.52)
        painter.drawText(value_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, value_text)
        if self._unit:
            painter.setFont(font(min(max(9.5, radius * 0.155), 12.0)))
            painter.setPen(QColor(PALETTE["muted"]))
            unit_rect = QRectF(plate.left(), plate.top() + plate.height() * 0.55, plate.width(), plate.height() * 0.36)
            painter.drawText(unit_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, self._unit)
        # pivot cap
        painter.setPen(QPen(QColor(PALETTE["text"]), 1.4))
        painter.setBrush(QColor(PALETTE["text"]))
        painter.drawEllipse(QPointF(cx, cy + radius * 0.02), max(2.2, radius * 0.035), max(2.2, radius * 0.035))
        painter.end()
