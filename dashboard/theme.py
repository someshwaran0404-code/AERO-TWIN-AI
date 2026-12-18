"""Light dashboard theme (inspired by the reference digital-twin layout)."""
from __future__ import annotations

PALETTE = {
    "bg": "#eef2f6",
    "card": "#ffffff",
    "card_alt": "#f6f8fb",
    "border": "#dfe6ee",
    "border_strong": "#c9d5e2",
    "text": "#17263a",
    "muted": "#6b7c93",
    "accent": "#0d9488",       # teal primary
    "accent_dark": "#0f766e",
    "accent_soft": "#e6f6f4",
    "blue": "#2563eb",
    "blue_soft": "#e8f0fe",
    "green": "#16a34a",
    "green_soft": "#e7f6ec",
    "orange": "#d97706",
    "orange_soft": "#fdf1dc",
    "red": "#dc2626",
    "red_soft": "#fdeaea",
    "purple": "#7c3aed",
    "purple_soft": "#f1eafe",
    "navy": "#0f2a43",
}

STATUS_COLORS = {
    "NORMAL": PALETTE["green"],
    "WARNING": PALETTE["orange"],
    "CRITICAL": PALETTE["red"],
    "NOT AVAILABLE": PALETTE["muted"],
    "MEASURED": PALETTE["blue"],
    "CALCULATED": PALETTE["orange"],
    "AI-PREDICTED": PALETTE["green"],
    "SIMULATED": PALETTE["purple"],
    "DATASET": PALETTE["muted"],
}

STATUS_SOFT = {
    "NORMAL": PALETTE["green_soft"],
    "WARNING": PALETTE["orange_soft"],
    "CRITICAL": PALETTE["red_soft"],
    "NOT AVAILABLE": "#eef1f5",
    "MEASURED": PALETTE["blue_soft"],
    "CALCULATED": PALETTE["orange_soft"],
    "AI-PREDICTED": PALETTE["green_soft"],
    "SIMULATED": PALETTE["purple_soft"],
}

SERIES_COLORS = ["#2563eb", "#0d9488", "#f59e0b", "#ef4444", "#7c3aed", "#0ea5e9", "#db2777", "#65a30d"]


def build_stylesheet() -> str:
    p = PALETTE
    return f"""
    * {{
        font-family: "Segoe UI", "Inter", "Arial", sans-serif;
        font-size: 13px;
        color: {p['text']};
    }}
    QMainWindow, QDialog {{
        background: {p['bg']};
    }}
    QWidget#root, QWidget#pageContent, QScrollArea#pageScroll, QWidget#pageScrollInner {{
        background: {p['bg']};
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QLabel#pageTitle {{
        font-size: 22px;
        font-weight: 700;
        color: {p['text']};
    }}
    QLabel#pageSubtitle {{
        font-size: 12.5px;
        color: {p['muted']};
    }}
    QLabel#cardTitle {{
        font-size: 14.5px;
        font-weight: 700;
        color: {p['text']};
    }}
    QLabel#cardSubtitle {{
        font-size: 11.5px;
        color: {p['muted']};
    }}
    QLabel#sectionLabel {{
        font-size: 11.5px;
        font-weight: 700;
        color: {p['muted']};
    }}
    QLabel#muted {{
        color: {p['muted']};
    }}
    QLabel#kpiLabel {{
        font-size: 11.5px;
        color: {p['muted']};
        font-weight: 600;
    }}
    QLabel#kpiValue {{
        font-size: 25px;
        font-weight: 700;
        color: {p['text']};
    }}
    QLabel#kpiSub {{
        font-size: 11.5px;
        color: {p['muted']};
    }}
    QLabel#bigNumber {{
        font-size: 34px;
        font-weight: 700;
        color: {p['text']};
    }}
    QFrame#card {{
        background: {p['card']};
        border: 1px solid {p['border']};
        border-radius: 16px;
    }}
    QFrame#card QLabel {{
        background: transparent;
    }}
    QFrame#subCard {{
        background: {p['card_alt']};
        border: 1px solid {p['border']};
        border-radius: 12px;
    }}
    QFrame#sidebar {{
        background: {p['card']};
        border-right: 1px solid {p['border']};
    }}
    QLabel#brand {{
        font-size: 19px;
        font-weight: 800;
        color: {p['navy']};
        letter-spacing: 0.5px;
    }}
    QLabel#brandSub {{
        font-size: 10.5px;
        color: {p['muted']};
    }}
    QListWidget#sidebarList {{
        background: transparent;
        border: none;
        outline: none;
        padding: 4px 6px;
    }}
    QListWidget#sidebarList::item {{
        padding: 10px 12px;
        margin: 2px 0px;
        border-radius: 10px;
        color: #465a72;
        font-size: 13px;
        font-weight: 600;
    }}
    QListWidget#sidebarList::item:hover {{
        background: #f1f5f9;
    }}
    QListWidget#sidebarList::item:selected {{
        background: {p['accent_soft']};
        color: {p['accent_dark']};
        border-left: 3px solid {p['accent']};
    }}
    QPushButton {{
        background: {p['card']};
        border: 1px solid {p['border_strong']};
        border-radius: 9px;
        padding: 7px 14px;
        font-weight: 600;
        color: {p['text']};
    }}
    QPushButton:hover {{
        background: #f1f5f9;
        border-color: #a9bccf;
    }}
    QPushButton:pressed {{
        background: #e2e8f0;
    }}
    QPushButton:disabled {{
        color: #a5b2c2;
        background: #f4f6f9;
        border-color: #e4e9ef;
    }}
    QPushButton#primaryBtn {{
        background: {p['accent']};
        color: #ffffff;
        border: 1px solid {p['accent']};
    }}
    QPushButton#primaryBtn:hover {{
        background: {p['accent_dark']};
    }}
    QPushButton#primaryBtn:disabled {{
        background: #9ad3cd;
        border-color: #9ad3cd;
        color: #f4fffd;
    }}
    QPushButton#blueBtn {{
        background: {p['blue']};
        color: #ffffff;
        border: 1px solid {p['blue']};
    }}
    QPushButton#blueBtn:hover {{
        background: #1d4ed8;
    }}
    QPushButton#blueBtn:disabled {{
        background: #a9c1f5;
        border-color: #a9c1f5;
        color: #f5f8ff;
    }}
    QPushButton#dangerBtn {{
        background: #ffffff;
        color: {p['red']};
        border: 1px solid #f3b6b6;
    }}
    QPushButton#dangerBtn:hover {{
        background: {p['red_soft']};
    }}
    QPushButton#warnBtn {{
        background: #ffffff;
        color: {p['orange']};
        border: 1px solid #f3d09a;
    }}
    QPushButton#warnBtn:hover {{
        background: {p['orange_soft']};
    }}
    QPushButton#ghostBtn {{
        background: transparent;
        border: 1px solid {p['border_strong']};
    }}
    QPushButton#ghostBtn:hover {{
        background: #f1f5f9;
    }}
    QPushButton#chipBtn {{
        background: {p['card_alt']};
        border: 1px solid {p['border']};
        border-radius: 14px;
        padding: 5px 12px;
        font-size: 12px;
        font-weight: 600;
        color: #465a72;
    }}
    QPushButton#chipBtn:checked {{
        background: {p['accent_soft']};
        border-color: {p['accent']};
        color: {p['accent_dark']};
    }}
    QComboBox, QLineEdit, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        background: #ffffff;
        border: 1px solid {p['border_strong']};
        border-radius: 8px;
        padding: 5px 8px;
        selection-background-color: {p['accent']};
        selection-color: #ffffff;
    }}
    QComboBox:focus, QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
        border: 1px solid {p['accent']};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 20px;
    }}
    QComboBox QAbstractItemView {{
        background: #ffffff;
        border: 1px solid {p['border_strong']};
        selection-background-color: {p['accent_soft']};
        selection-color: {p['text']};
        outline: none;
        padding: 3px;
    }}
    QCheckBox {{
        spacing: 7px;
        color: {p['text']};
    }}
    QCheckBox::indicator {{
        width: 16px;
        height: 16px;
        border-radius: 4px;
        border: 1px solid {p['border_strong']};
        background: #ffffff;
    }}
    QCheckBox::indicator:checked {{
        background: {p['accent']};
        border-color: {p['accent']};
        image: none;
    }}
    QSlider::groove:horizontal {{
        height: 5px;
        background: #dde5ee;
        border-radius: 3px;
    }}
    QSlider::sub-page:horizontal {{
        background: {p['accent']};
        border-radius: 3px;
    }}
    QSlider::handle:horizontal {{
        background: #ffffff;
        border: 2px solid {p['accent']};
        width: 14px;
        height: 14px;
        margin: -6px 0;
        border-radius: 8px;
    }}
    QTableWidget {{
        background: #ffffff;
        alternate-background-color: #f7f9fc;
        border: 1px solid {p['border']};
        border-radius: 10px;
        gridline-color: #eef2f6;
        selection-background-color: {p['accent_soft']};
        selection-color: {p['text']};
        outline: none;
    }}
    QTableWidget::item {{
        padding: 4px 6px;
    }}
    QHeaderView::section {{
        background: #f3f6fa;
        color: #54677e;
        border: none;
        border-bottom: 1px solid {p['border']};
        padding: 6px 8px;
        font-size: 11.5px;
        font-weight: 700;
    }}
    QTableCornerButton::section {{
        background: #f3f6fa;
        border: none;
    }}
    QTabWidget::pane {{
        border: 1px solid {p['border']};
        border-radius: 12px;
        background: {p['card']};
        top: -1px;
        padding: 4px;
    }}
    QTabBar::tab {{
        background: transparent;
        color: {p['muted']};
        padding: 8px 16px;
        margin-right: 4px;
        font-weight: 600;
        border-top-left-radius: 9px;
        border-top-right-radius: 9px;
    }}
    QTabBar::tab:selected {{
        background: {p['card']};
        color: {p['accent_dark']};
        border: 1px solid {p['border']};
        border-bottom: 2px solid {p['accent']};
    }}
    QTabBar::tab:hover:!selected {{
        color: {p['text']};
    }}
    QProgressBar {{
        background: #e8edf3;
        border: none;
        border-radius: 5px;
        height: 10px;
        text-align: center;
        font-size: 10px;
        color: transparent;
    }}
    QProgressBar::chunk {{
        border-radius: 5px;
        background: {p['accent']};
    }}
    QGroupBox {{
        border: 1px solid {p['border']};
        border-radius: 12px;
        margin-top: 12px;
        padding: 12px 10px 10px 10px;
        font-weight: 700;
        background: {p['card_alt']};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 12px;
        padding: 0 5px;
        color: {p['muted']};
    }}
    QSplitter::handle {{
        background: transparent;
    }}
    QToolTip {{
        background: #17263a;
        color: #ffffff;
        border: none;
        padding: 5px 8px;
        border-radius: 6px;
    }}
    QStatusBar {{
        background: {p['card']};
        border-top: 1px solid {p['border']};
        color: {p['muted']};
    }}
    QStatusBar::item {{
        border: none;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: #c5d1de;
        border-radius: 4px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: #a9b9ca;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: #c5d1de;
        border-radius: 4px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    QMenu {{
        background: #ffffff;
        border: 1px solid {p['border_strong']};
        border-radius: 8px;
        padding: 4px;
    }}
    QMenu::item {{
        padding: 6px 18px;
        border-radius: 5px;
    }}
    QMenu::item:selected {{
        background: {p['accent_soft']};
    }}
    """


def apply_theme(app) -> None:
    """Apply the Fusion style, default font and stylesheet to the QApplication."""
    from PySide6.QtGui import QFont

    app.setStyle("Fusion")
    font = QFont()
    font.setFamilies(["Segoe UI", "Inter", "Arial"])
    font.setPointSize(10)
    app.setFont(font)
    app.setStyleSheet(build_stylesheet())
