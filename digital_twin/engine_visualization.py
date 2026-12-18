"""Animated 2D turbofan schematic rendered with QPainter (light dashboard style).

The drawing reacts to the live twin state: fan blades spin with N1 speed,
compressor/turbine stage colours follow gas temperature, the combustor glow
follows T4, exhaust plumes grow with thrust, degraded components are
highlighted and floating sensor callout pills report live values.

Everything shown is SIMULATED / CALCULATED - never a real measurement.
"""
from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QFont, QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QSizePolicy, QWidget

# Light palette in the style of the reference dashboard.
LIGHT = {
    "card": "#ffffff",
    "panel": "#f3f6fa",
    "panel_alt": "#e9eef5",
    "border": "#dbe3ec",
    "text": "#17263a",
    "muted": "#6b7c93",
    "blue": "#2563eb",
    "teal": "#0ea5a4",
    "green": "#16a34a",
    "orange": "#f59e0b",
    "red": "#ef4444",
    "purple": "#8b5cf6",
    "steel": "#8ea2b8",
}

_HEAT_STOPS: list[tuple[float, QColor]] = [
    (0.00, QColor("#3b82c4")),
    (0.35, QColor("#38bdf8")),
    (0.60, QColor("#f5a623")),
    (0.80, QColor("#fb7a3c")),
    (1.00, QColor("#ef4444")),
]


def heat_color(fraction: float, alpha: int = 255) -> QColor:
    """Blue -> cyan -> amber -> orange -> red colour for a 0..1 fraction."""
    f = min(max(float(fraction), 0.0), 1.0)
    for (f0, c0), (f1, c1) in zip(_HEAT_STOPS, _HEAT_STOPS[1:]):
        if f <= f1:
            t = 0.0 if f1 == f0 else (f - f0) / (f1 - f0)
            return QColor(
                int(c0.red() + (c1.red() - c0.red()) * t),
                int(c0.green() + (c1.green() - c0.green()) * t),
                int(c0.blue() + (c1.blue() - c0.blue()) * t),
                alpha,
            )
    c = QColor(_HEAT_STOPS[-1][1])
    c.setAlpha(alpha)
    return c


def _font(pixel_size: float, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    """Default application font at an explicit pixel size (safe in offscreen mode)."""
    font = QFont()
    font.setPixelSize(max(8, int(pixel_size)))
    font.setWeight(weight)
    return font


def _state_from_snapshot(snapshot) -> dict[str, Any]:
    """Reduce a TwinSnapshot to the drawing state."""
    r = snapshot.result
    limit = getattr(r, "egt_limit_k", 1320.0) or 1320.0
    readings = {key: float(reading.value) for key, reading in (snapshot.sensor_readings or {}).items()}
    return {
        "n1_pct": float(snapshot.n1_pct_actual),
        "n2_pct": float(r.n2_pct),
        "n1_rpm": float(r.n1_rpm),
        "n2_rpm": float(r.n2_rpm),
        "egt_k": float(readings.get("EGT", r.egt_k)),
        "egt_cycle_k": float(r.egt_k),
        "egt_limit_k": float(limit),
        "t3_k": float(r.t3_k),
        "t4_k": float(r.t4_k),
        "t45_k": float(r.t45_k),
        "thrust_kn": float(readings.get("THRUST", r.thrust_kn)),
        "fuel_flow_kg_s": float(readings.get("FUEL", r.m_fuel_kg_s)),
        "oil_pressure_bar": float(readings.get("OIL_P", 0.0)) / 1.0e5,
        "oil_temperature_c": float(readings.get("OIL_T", 0.0)) - 273.15,
        "vibration_mm_s": float(readings.get("VIB", 0.0)),
        "oil_p_bar": float(readings.get("OIL_P", 0.0)) / 1.0e5,
        "health_index": float(snapshot.health_index),
        "health_status": snapshot.health_status,
        "component_health": dict(snapshot.component_health),
        "faults": list(snapshot.fault_labels),
        "flags": list(snapshot.flags),
    }


def _pill_specs(state: dict[str, Any]) -> list[dict[str, Any]]:
    """Callout pills: text, dot colour and fractional anchor (left, top)."""
    return [
        {"text": f"N1: {state.get('n1_rpm', 0.0):,.0f} rpm", "color": LIGHT["blue"], "x": 0.040, "y": 0.135},
        {"text": f"N2: {state.get('n2_rpm', 0.0):,.0f} rpm", "color": LIGHT["blue"], "x": 0.235, "y": 0.135},
        {"text": f"Fuel: {state.get('fuel_flow_kg_s', 0.0):.3f} kg/s", "color": LIGHT["green"], "x": 0.430, "y": 0.135},
        {"text": f"EGT: {state.get('egt_k', 0.0):,.0f} K", "color": LIGHT["orange"], "x": 0.625, "y": 0.135},
        {"text": f"Thrust: {state.get('thrust_kn', 0.0):.1f} kN", "color": LIGHT["teal"], "x": 0.060, "y": 0.845},
        {"text": f"Oil P: {state.get('oil_pressure_bar', 0.0):.2f} bar", "color": LIGHT["blue"], "x": 0.275, "y": 0.845},
        {"text": f"Vibration: {state.get('vibration_mm_s', 0.0):.1f} mm/s", "color": LIGHT["red"], "x": 0.490, "y": 0.845},
    ]


def _pill_width(text: str, font_px: float) -> float:
    font = _font(font_px, QFont.Weight.DemiBold)
    metrics = QFontMetricsF(font)
    pad = 0.55 * font_px
    dot_r = 0.27 * font_px
    gap = 0.45 * font_px
    return pad + 2 * dot_r + gap + metrics.horizontalAdvance(text) + pad


def _draw_pill_row(painter: QPainter, x0: float, x1: float, y: float, specs: list[dict[str, Any]], font_px: float) -> None:
    """Draw a row of callout pills, shrinking the font so they never overlap."""
    if not specs:
        return
    avail = max(x1 - x0, 40.0)
    px = float(font_px)
    gap = max(6.0, 0.9 * px)
    widths = [_pill_width(spec["text"], px) for spec in specs]
    while px > 7.5 and sum(widths) + gap * (len(specs) - 1) > avail:
        px -= 0.5
        gap = max(5.0, 0.9 * px)
        widths = [_pill_width(spec["text"], px) for spec in specs]
    shown = list(specs)
    while len(shown) > 1 and sum(widths) + gap * (len(shown) - 1) > avail:
        shown = shown[:-1]
        widths = widths[:-1]
    total = sum(widths) + gap * (len(shown) - 1)
    x = x0 + max(0.0, (avail - total) / 2.0)
    for spec, width in zip(shown, widths):
        _draw_pill(painter, x, y, spec["text"], spec["color"], px, width)
        x += width + gap


def _draw_pill(painter: QPainter, x: float, y: float, text: str, dot_color: str, font_px: float, width: float | None = None) -> QRectF:
    """Draw a white rounded sensor callout pill with a coloured dot."""
    font = _font(font_px, QFont.Weight.DemiBold)
    painter.setFont(font)
    metrics = QFontMetricsF(font)
    text_w = metrics.horizontalAdvance(text)
    pad = 0.55 * font_px
    dot_r = 0.27 * font_px
    gap = 0.45 * font_px
    width = width if width is not None else pad + 2 * dot_r + gap + text_w + pad
    height = max(1.78 * font_px, 18.0)
    rect = QRectF(x, y, width, height)
    # soft shadow
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(20, 40, 70, 28))
    painter.drawRoundedRect(rect.translated(0, 2.0), height / 2, height / 2)
    painter.setBrush(QColor(255, 255, 255, 244))
    painter.setPen(QPen(QColor("#d7e0ea"), 1.0))
    painter.drawRoundedRect(rect, height / 2, height / 2)
    # dot with halo
    cx = rect.x() + pad + dot_r
    cy = rect.center().y()
    halo = QColor(dot_color)
    halo.setAlpha(55)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(halo)
    painter.drawEllipse(QPointF(cx, cy), dot_r * 1.55, dot_r * 1.55)
    painter.setBrush(QColor(dot_color))
    painter.drawEllipse(QPointF(cx, cy), dot_r, dot_r)
    painter.setPen(QColor(LIGHT["text"]))
    text_rect = QRectF(cx + dot_r + gap, rect.y(), text_w + 2, rect.height())
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, text)
    return rect


def paint_engine_schematic(painter: QPainter, rect: QRectF, state: dict[str, Any], blade_phase: float = 0.0) -> None:
    """Paint the light-style turbofan schematic with callouts into ``rect``."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    w, h = rect.width(), rect.height()
    ox, oy = rect.x(), rect.y()

    def X(u: float) -> float:
        return ox + u * w

    def Y(v: float) -> float:
        return oy + v * h

    # ---- background --------------------------------------------------------
    bg = QLinearGradient(X(0), Y(0), X(0.3), Y(1))
    bg.setColorAt(0.0, QColor("#ffffff"))
    bg.setColorAt(0.65, QColor("#f5f8fb"))
    bg.setColorAt(1.0, QColor("#eaf0f6"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(bg))
    painter.drawRoundedRect(rect, 14, 14)

    cy = Y(0.53)
    x_nac0, x_nac1 = X(0.065), X(0.835)
    nac_top, nac_bot = cy - 0.215 * h, cy + 0.215 * h

    n1_frac = min(max(state.get("n1_pct", 0.0) / 100.0, 0.0), 1.1)
    n2_frac = min(max(state.get("n2_pct", 0.0) / 100.0, 0.0), 1.1)
    t4_frac = min(max((state.get("t4_k", 900.0) - 600.0) / 1250.0, 0.0), 1.0)
    egt_frac = min(max((state.get("egt_cycle_k", state.get("egt_k", 600.0)) - 500.0) / 850.0, 0.0), 1.0)
    t3_frac = min(max((state.get("t3_k", 400.0) - 350.0) / 900.0, 0.0), 1.0)
    thrust_frac = min(max(state.get("thrust_kn", 0.0) / 70.0, 0.0), 1.0)
    comp = state.get("component_health", {}) or {}
    egt_limit = state.get("egt_limit_k", 1320.0)

    # ---- soft floor shadow under the engine --------------------------------
    shadow = QRadialGradient(QPointF(X(0.46), cy + 0.235 * h), 0.40 * w)
    shadow.setColorAt(0.0, QColor(30, 55, 90, 34))
    shadow.setColorAt(1.0, QColor(30, 55, 90, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(shadow))
    painter.drawEllipse(QRectF(X(0.08), cy + 0.19 * h, 0.76 * w, 0.10 * h))

    # ---- bypass streamlines (behind core) ----------------------------------
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for i, frac in enumerate((0.22, 0.36, 0.64, 0.78)):
        y_line = cy + (frac * 2.0 - 1.0) * 0.135 * h
        pen = QPen(QColor(14, 165, 164, 60 + int(70 * n1_frac)), max(1.2, 0.0035 * h))
        pen.setDashPattern([0.6, 0.5])
        pen.setDashOffset(-(blade_phase * 2.2 + i * 0.37))
        painter.setPen(pen)
        y_end = cy + (frac * 2.0 - 1.0) * 0.115 * h
        painter.drawLine(QPointF(X(0.185), y_line), QPointF(X(0.875), y_end))

    # ---- nacelle (metallic light casing) -----------------------------------
    nacelle = QPainterPath()
    nacelle.moveTo(x_nac0, cy)
    nacelle.cubicTo(X(0.072), nac_top + 0.035 * h, X(0.115), nac_top, X(0.22), nac_top)
    nacelle.lineTo(X(0.70), cy - 0.172 * h)
    nacelle.cubicTo(X(0.775), cy - 0.160 * h, x_nac1 - 0.012 * w, cy - 0.118 * h, x_nac1, cy - 0.085 * h)
    nacelle.lineTo(x_nac1, cy + 0.085 * h)
    nacelle.cubicTo(x_nac1 - 0.012 * w, cy + 0.118 * h, X(0.775), cy + 0.160 * h, X(0.70), cy + 0.172 * h)
    nacelle.lineTo(X(0.22), nac_bot)
    nacelle.cubicTo(X(0.115), nac_bot, X(0.072), nac_bot - 0.035 * h, x_nac0, cy)
    nacelle.closeSubpath()
    body_grad = QLinearGradient(0, nac_top, 0, nac_bot)
    body_grad.setColorAt(0.0, QColor("#f4f7fb"))
    body_grad.setColorAt(0.30, QColor("#d5dee9"))
    body_grad.setColorAt(0.62, QColor("#b3c2d3"))
    body_grad.setColorAt(1.0, QColor("#dfe7f0"))
    painter.setBrush(QBrush(body_grad))
    painter.setPen(QPen(QColor("#7f93aa"), max(1.3, 0.0038 * h)))
    painter.drawPath(nacelle)
    # casing highlight line
    painter.setPen(QPen(QColor(255, 255, 255, 150), max(1.0, 0.003 * h)))
    painter.drawArc(QRectF(X(0.085), nac_top + 0.018 * h, 0.36 * w, 0.12 * h), 30 * 16, 110 * 16)

    # inner cut-away (bright, shows the core)
    inner = QPainterPath()
    inner.moveTo(X(0.150), cy)
    inner.cubicTo(X(0.165), cy - 0.145 * h, X(0.235), cy - 0.150 * h, X(0.30), cy - 0.140 * h)
    inner.lineTo(X(0.70), cy - 0.122 * h)
    inner.lineTo(X(0.80), cy - 0.082 * h)
    inner.lineTo(X(0.80), cy + 0.082 * h)
    inner.lineTo(X(0.70), cy + 0.122 * h)
    inner.lineTo(X(0.30), cy + 0.140 * h)
    inner.cubicTo(X(0.235), cy + 0.150 * h, X(0.165), cy + 0.145 * h, X(0.150), cy)
    inner.closeSubpath()
    inner_grad = QLinearGradient(0, cy - 0.15 * h, 0, cy + 0.15 * h)
    inner_grad.setColorAt(0.0, QColor("#fbfdff"))
    inner_grad.setColorAt(0.5, QColor("#eef3f8"))
    inner_grad.setColorAt(1.0, QColor("#dde6f0"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(inner_grad))
    painter.drawPath(inner)

    # ---- fan ---------------------------------------------------------------
    fan_x = X(0.160)
    fan_r = 0.142 * h
    fan_hub = 0.040 * h
    # fan shroud ring
    painter.setPen(QPen(QColor("#7f93aa"), max(1.4, 0.004 * h)))
    painter.setBrush(QColor("#cfdae7"))
    painter.drawEllipse(QRectF(fan_x - 0.022 * w, cy - fan_r - 0.012 * h, 0.044 * w, 2 * (fan_r + 0.012 * h)))
    painter.setPen(QPen(QColor("#94a8bf"), 1.2))
    painter.setBrush(QColor("#263649"))
    painter.drawEllipse(QRectF(fan_x - 0.017 * w, cy - fan_r, 0.034 * w, 2 * fan_r))
    # spinner cone
    spinner = QPolygonF([
        QPointF(fan_x + 0.032 * w, cy),
        QPointF(fan_x - 0.010 * w, cy - fan_hub),
        QPointF(fan_x - 0.010 * w, cy + fan_hub),
    ])
    painter.setPen(QPen(QColor("#8fa3ba"), 1.0))
    painter.setBrush(QColor("#e8eef5"))
    painter.drawPolygon(spinner)
    # rotating fan blades (translucent steel, seen through the fan face)
    n_blades = 14
    for k in range(n_blades):
        ang = blade_phase * (0.55 + 0.65 * n1_frac) + k * 2.0 * math.pi / n_blades
        s = math.sin(ang)
        depth = math.cos(ang)
        y_b = cy + s * (fan_hub + (fan_r - fan_hub) * 0.94)
        length = (fan_r - fan_hub) * (0.32 + 0.42 * abs(depth))
        alpha = int(95 + 140 * (0.5 + 0.5 * depth))
        pen = QPen(QColor(225, 236, 248, alpha), max(1.6, 0.006 * h * (0.55 + 0.45 * abs(depth))))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        tilt = 0.20 * (fan_r - fan_hub) * (1.0 if depth >= 0 else -1.0)
        painter.drawLine(QPointF(fan_x, y_b), QPointF(fan_x + tilt, y_b - s * length * 0.10))
    # fan hub
    painter.setPen(QPen(QColor("#d7e2ee"), 2.0))
    painter.setBrush(QColor("#5b7089"))
    painter.drawEllipse(QPointF(fan_x, cy), fan_hub * 0.72, fan_hub * 0.72)

    # ---- core casing -------------------------------------------------------
    core_top = cy - 0.092 * h
    core_bot = cy + 0.092 * h
    core = QPainterPath()
    core.moveTo(X(0.225), cy - 0.066 * h)
    core.lineTo(X(0.295), core_top)
    core.lineTo(X(0.625), core_top)
    core.lineTo(X(0.805), cy - 0.046 * h)
    core.lineTo(X(0.805), cy + 0.046 * h)
    core.lineTo(X(0.625), core_bot)
    core.lineTo(X(0.295), core_bot)
    core.lineTo(X(0.225), cy + 0.066 * h)
    core.closeSubpath()
    core_grad = QLinearGradient(0, core_top, 0, core_bot)
    core_grad.setColorAt(0.0, QColor("#f1f5f9"))
    core_grad.setColorAt(0.35, QColor("#cdd8e5"))
    core_grad.setColorAt(0.65, QColor("#b9c7d8"))
    core_grad.setColorAt(1.0, QColor("#e4ebf3"))
    painter.setPen(QPen(QColor("#71869e"), max(1.0, 0.003 * h)))
    painter.setBrush(QBrush(core_grad))
    painter.drawPath(core)
    # splitter
    painter.setPen(QPen(QColor("#71869e"), 1.5))
    painter.drawLine(QPointF(X(0.225), cy - 0.066 * h), QPointF(X(0.225), cy + 0.066 * h))

    # ---- HPC stages --------------------------------------------------------
    n_hpc = 6
    hpc_x0, hpc_x1 = 0.300, 0.440
    for i in range(n_hpc):
        u = hpc_x0 + (hpc_x1 - hpc_x0) * i / (n_hpc - 1)
        half = (0.076 - 0.016 * i / (n_hpc - 1)) * h
        frac = t3_frac * (0.45 + 0.45 * i / (n_hpc - 1))
        painter.setPen(QPen(heat_color(frac, 235), max(1.8, 0.0065 * h)))
        painter.drawLine(QPointF(X(u), cy - half), QPointF(X(u), cy + half))

    # ---- combustor ---------------------------------------------------------
    comb = QRectF(X(0.452), cy - 0.060 * h, 0.088 * w, 0.120 * h)
    painter.setPen(QPen(QColor("#8d9db0"), max(1.2, 0.003 * h)))
    painter.setBrush(QColor("#dfe6ee"))
    painter.drawRoundedRect(comb, 10, 10)
    flicker = 0.90 + 0.10 * math.sin(blade_phase * 7.3) * math.sin(blade_phase * 2.1)
    glow = QRadialGradient(comb.center(), comb.width() * 0.72)
    hot = heat_color(0.30 + 0.65 * t4_frac)
    hot.setAlpha(int(150 + 90 * t4_frac))
    glow.setColorAt(0.0, QColor(255, 246, 214, int(235 * flicker)))
    glow.setColorAt(0.42, hot)
    glow.setColorAt(1.0, QColor(hot.red(), hot.green(), hot.blue(), 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(glow))
    painter.drawEllipse(comb.center(), comb.width() * 0.52, comb.height() * 0.47 * (0.85 + 0.15 * t4_frac))
    painter.setPen(QPen(QColor("#64748b"), 1.4))
    painter.drawLine(QPointF(X(0.437), cy - 0.082 * h), QPointF(X(0.470), cy - 0.040 * h))

    # ---- HPT / LPT stages --------------------------------------------------
    n_turb = 4
    tb_x0, tb_x1 = 0.560, 0.640
    for i in range(n_turb):
        u = tb_x0 + (tb_x1 - tb_x0) * i / (n_turb - 1)
        half = (0.070 + 0.012 * i / (n_turb - 1)) * h
        frac = t4_frac * (0.68 - 0.26 * i / (n_turb - 1))
        painter.setPen(QPen(heat_color(frac, 240), max(2.0, 0.0075 * h)))
        painter.drawLine(QPointF(X(u), cy - half), QPointF(X(u), cy + half))
    # LP/HP shaft
    painter.setPen(QPen(QColor("#64748b"), 1.6, Qt.PenStyle.DashLine))
    painter.drawLine(QPointF(fan_x, cy), QPointF(X(0.585), cy))

    # ---- exhaust plumes ----------------------------------------------------
    plume_len = (0.045 + 0.115 * thrust_frac) * w * (0.55 + 0.45 * min(n1_frac, 1.0))
    byp_len = plume_len * 1.12
    # bypass plume (cool teal ribbons above/below)
    for sign in (-1.0, 1.0):
        path = QPainterPath()
        path.moveTo(X(0.835), cy + sign * 0.115 * h)
        path.cubicTo(X(0.835) + byp_len * 0.35, cy + sign * 0.110 * h,
                     X(0.835) + byp_len * 0.72, cy + sign * 0.090 * h,
                     X(0.835) + byp_len, cy + sign * 0.075 * h)
        pen = QPen(QColor(14, 165, 164, 110), max(2.0, 0.006 * h))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
    # core plume
    core_plume = QPainterPath()
    core_plume.moveTo(X(0.805), cy - 0.040 * h)
    core_plume.cubicTo(X(0.805) + plume_len * 0.35, cy - 0.035 * h, X(0.805) + plume_len * 0.75, cy - 0.010 * h, X(0.805) + plume_len, cy)
    core_plume.cubicTo(X(0.805) + plume_len * 0.75, cy + 0.010 * h, X(0.805) + plume_len * 0.35, cy + 0.035 * h, X(0.805), cy + 0.040 * h)
    core_plume.closeSubpath()
    p_grad = QLinearGradient(X(0.805), 0, X(0.805) + plume_len, 0)
    start = heat_color(0.35 + 0.5 * egt_frac, 150)
    end = QColor(start.red(), start.green(), start.blue(), 0)
    p_grad.setColorAt(0.0, start)
    p_grad.setColorAt(1.0, end)
    painter.setPen(QPen(heat_color(0.40 + 0.4 * egt_frac, 200), 1.6))
    painter.setBrush(QBrush(p_grad))
    painter.drawPath(core_plume)

    # ---- degraded component highlights -------------------------------------
    def highlight(rect_: QRectF, label: str, level: float) -> None:
        if level >= 0.995:
            return
        pulse = 0.55 + 0.35 * math.sin(blade_phase * 5.0)
        alpha = int(90 + 110 * pulse)
        painter.setPen(QPen(QColor(239, 68, 68, alpha), 2.0, Qt.PenStyle.DashLine))
        painter.setBrush(QColor(239, 68, 68, 22))
        painter.drawRoundedRect(rect_, 7, 7)
        painter.setFont(_font(0.022 * h, QFont.Weight.Bold))
        painter.setPen(QColor("#b91c1c"))
        painter.drawText(rect_.adjusted(4, 1, -4, -1), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter, label)

    hpc_health = comp.get("hpc", 1.0) if comp else 1.0
    turbine_health = min(comp.get("hpt", 1.0), comp.get("lpt", 1.0)) if comp else 1.0
    comb_health = comp.get("combustor", 1.0) if comp else 1.0
    highlight(QRectF(X(0.282), core_top - 4, 0.175 * w, core_bot - core_top + 8), "HPC DEGRADED", hpc_health)
    highlight(QRectF(X(0.448), cy - 0.072 * h, 0.096 * w, 0.144 * h), "COMBUSTOR", comb_health)
    highlight(QRectF(X(0.545), core_top - 4, 0.110 * w, core_bot - core_top + 8), "TURBINE DEGRADED", turbine_health)

    # ---- titles ------------------------------------------------------------
    # Typography scales with the smaller of width / height so the header and
    # callout pills stay proportional in both wide and tall card layouts.
    s = min(w / 760.0, h / 430.0)
    title_px = min(max(15.0 * s, 11.0), 25.0)
    if w < 520:
        title_px = min(title_px, 15.0)
    painter.setPen(QColor(LIGHT["text"]))
    painter.setFont(_font(title_px, QFont.Weight.Bold))
    painter.drawText(QRectF(X(0.032), Y(0.022), 0.56 * w, 0.062 * h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                     "Turbofan REF-TF-01")
    painter.setPen(QColor(LIGHT["muted"]))
    sub_px = min(max(9.0 * s, 7.5), 14.0)
    painter.setFont(_font(sub_px))
    subtitle = "Digital twin  ·  two-spool high-bypass  ·  SIMULATED / CALCULATED"
    sub_metrics = QFontMetricsF(_font(sub_px))
    sub_rect = QRectF(X(0.032), Y(0.076), 0.62 * w, 0.042 * h)
    elided = sub_metrics.elidedText(subtitle, Qt.TextElideMode.ElideRight, sub_rect.width())
    painter.drawText(sub_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, elided)

    # status badge top-right
    status = state.get("health_status", "NORMAL")
    status_color = {"NORMAL": LIGHT["green"], "WARNING": LIGHT["orange"], "CRITICAL": LIGHT["red"]}.get(status, LIGHT["teal"])
    badge_px = min(max(10.0 * s, 8.0), 14.0)
    badge_font = _font(badge_px, QFont.Weight.Bold)
    painter.setFont(badge_font)
    badge_text = f"{status}  ·  HI {state.get('health_index', 0.0):.1f} %"
    fm = QFontMetricsF(badge_font)
    bw = fm.horizontalAdvance(badge_text) + 2.2 * badge_px
    bh = max(1.9 * badge_px, 20.0)
    badge = QRectF(X(0.972) - bw, Y(0.026), bw, bh)
    fill = QColor(status_color)
    fill.setAlpha(28)
    painter.setPen(QPen(QColor(status_color), 1.2))
    painter.setBrush(fill)
    painter.drawRoundedRect(badge, bh / 2, bh / 2)
    painter.setPen(QColor(status_color).darker(125))
    painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, badge_text)

    # ---- floating callout pills -------------------------------------------
    pill_px = min(max(10.0 * s, 8.0), 14.0)
    pill_specs = _pill_specs(state)
    top_specs = [spec for spec in pill_specs if spec["y"] < 0.5]
    bottom_specs = [spec for spec in pill_specs if spec["y"] >= 0.5]
    row_h = max(1.78 * pill_px, 18.0)
    _draw_pill_row(painter, X(0.032), X(0.972), Y(0.150), top_specs, pill_px)
    _draw_pill_row(painter, X(0.032), X(0.972), Y(0.835), bottom_specs, pill_px)

    # EGT pill turns red when near/over the limit
    if state.get("egt_cycle_k", state.get("egt_k", 0.0)) > egt_limit:
        painter.setPen(QColor(LIGHT["red"]))
        painter.setFont(_font(max(8, 0.028 * h), QFont.Weight.Bold))
        painter.drawText(QRectF(X(0.60), Y(0.185), 0.36 * w, 0.05 * h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "EGT LIMIT EXCEEDED")

    faults = state.get("faults") or []
    if faults:
        painter.setPen(QColor("#b45309"))
        painter.setFont(_font(max(8, 0.029 * h), QFont.Weight.DemiBold))
        painter.drawText(QRectF(X(0.040), Y(0.925), 0.92 * w, 0.055 * h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         "FAULT INJECTED (SIMULATED): " + "  |  ".join(faults))
    else:
        painter.setPen(QColor(LIGHT["muted"]))
        painter.setFont(_font(max(8, 0.026 * h)))
        painter.drawText(QRectF(X(0.040), Y(0.925), 0.92 * w, 0.055 * h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         "No fault injected  ·  values are SIMULATED virtual sensor readings, not real measurements")

    painter.restore()


class EngineSchematicWidget(QWidget):
    """Live animated turbofan schematic (feeds from :class:`TwinSnapshot`)."""

    def __init__(self, parent=None, animate: bool = True):
        super().__init__(parent)
        self._state: dict[str, Any] = {
            "n1_pct": 0.0, "n2_pct": 0.0, "n1_rpm": 0.0, "n2_rpm": 0.0, "egt_k": 300.0, "egt_cycle_k": 300.0,
            "egt_limit_k": 1320.0, "t3_k": 300.0, "t4_k": 300.0, "t45_k": 300.0, "thrust_kn": 0.0,
            "fuel_flow_kg_s": 0.0, "oil_pressure_bar": 0.0, "vibration_mm_s": 0.0, "health_index": 100.0,
            "health_status": "NORMAL", "component_health": {}, "faults": [], "flags": [],
        }
        self._phase = 0.0
        self._speed_factor = 1.0
        self._animate = bool(animate)
        self.setMinimumSize(QSize(420, 300))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setObjectName("EngineSchematic")
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._on_tick)

    # ---------------------------------------------------------------- updates
    def set_snapshot(self, snapshot) -> None:
        if snapshot is None:
            return
        self._state = _state_from_snapshot(snapshot)
        self.update()

    def set_state(self, state: dict[str, Any]) -> None:
        self._state.update(state)
        self.update()

    def set_animation_enabled(self, enabled: bool) -> None:
        self._animate = bool(enabled)
        if not enabled:
            self._timer.stop()

    def set_speed_factor(self, factor: float) -> None:
        self._speed_factor = float(min(max(factor, 0.1), 10.0))

    def showEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().showEvent(event)
        if self._animate and not self._timer.isActive():
            self._timer.start()

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt naming
        super().hideEvent(event)
        self._timer.stop()

    def _on_tick(self) -> None:
        n1_frac = min(max(self._state.get("n1_pct", 0.0) / 100.0, 0.0), 1.1)
        self._phase += 0.10 * (0.25 + n1_frac) * self._speed_factor
        self.update()

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802 - Qt naming
        painter = QPainter(self)
        paint_engine_schematic(painter, QRectF(self.rect()), self._state, self._phase)
        painter.end()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(820, 480)
