"""Main window: sidebar navigation, stacked pages, status bar and lifecycle wiring."""
from __future__ import annotations

import time

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from config.settings import APP_FULL_NAME, APP_NAME, APP_TAGLINE, APP_VERSION
from dashboard.theme import PALETTE
from dashboard.widgets.common import relax_wrapped_labels
from dashboard.pages.dataset_manager import DatasetManagerPage
from dashboard.pages.digital_twin_page import DigitalTwinPage
from dashboard.pages.fault_diagnosis import FaultDiagnosisPage
from dashboard.pages.mission_overview import MissionOverviewPage
from dashboard.pages.performance_page import PerformancePage
from dashboard.pages.predictive_maintenance import PredictiveMaintenancePage
from dashboard.pages.reports_page import ReportsPage
from dashboard.pages.sensor_monitoring import SensorMonitoringPage
from dashboard.pages.settings_page import SettingsPage
from dashboard.pages.simulation_page import SimulationPage

NAV_ITEMS: list[tuple[str, str, str]] = [
    ("overview", "Mission Overview", "Live digital twin overview and system readiness"),
    ("dataset", "Dataset Manager", "NASA C-MAPSS loader, processed datasets and custom upload wizard"),
    ("twin", "Engine Digital Twin", "Interactive REF-TF-01 reference turbofan"),
    ("simulation", "Engine Simulation", "Real-time worker-driven simulation with live plots"),
    ("performance", "Performance Analysis", "Cycle station analysis, sweeps and measured channel charts"),
    ("ai", "AI Predictive Maintenance", "Validated NASA C-MAPSS RUL, anomaly and health models"),
    ("sensors", "Sensor Monitoring", "Virtual sensor trends and measured dataset channels"),
    ("diagnosis", "Fault Diagnosis", "Model-based diagnosis from twin deviation signatures"),
    ("reports", "Engineering Reports", "Compose and export PDF / CSV / Excel reports"),
    ("settings", "Settings", "Preferences, paths and installation status"),
]
NAV_KEYS = [key for key, _title, _tip in NAV_ITEMS]
PAGE_CLASSES = {
    "overview": MissionOverviewPage,
    "dataset": DatasetManagerPage,
    "twin": DigitalTwinPage,
    "simulation": SimulationPage,
    "performance": PerformancePage,
    "ai": PredictiveMaintenancePage,
    "sensors": SensorMonitoringPage,
    "diagnosis": FaultDiagnosisPage,
    "reports": ReportsPage,
    "settings": SettingsPage,
}


class MainWindow(QMainWindow):
    """Top-level application window with a left navigation sidebar."""

    def __init__(self, state, restore_session: bool = True, parent=None):
        super().__init__(parent)
        self.state = state
        self._closing = False
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION} — {APP_FULL_NAME}")
        self.setMinimumSize(QSize(1120, 700))
        self.resize(1480, 920)

        central = QWidget()
        central.setObjectName("pageContent")
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ---- sidebar ---------------------------------------------------------
        self.sidebar = QFrame()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setFixedWidth(236)
        side_layout = QVBoxLayout(self.sidebar)
        side_layout.setContentsMargins(14, 18, 12, 12)
        side_layout.setSpacing(4)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(8)
        logo = QLabel("A")
        logo.setFixedSize(34, 34)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setStyleSheet(
            f"background: {PALETTE['accent']}; color: #ffffff; font-weight: 800; font-size: 17px; border-radius: 10px;"
        )
        brand_col = QVBoxLayout()
        brand_col.setSpacing(0)
        brand = QLabel(APP_NAME)
        brand.setObjectName("brand")
        brand_sub = QLabel("Digital Twin · Predictive Maintenance")
        brand_sub.setObjectName("brandSub")
        brand_col.addWidget(brand)
        brand_col.addWidget(brand_sub)
        brand_row.addWidget(logo)
        brand_row.addLayout(brand_col, 1)
        side_layout.addLayout(brand_row)

        tagline = QLabel(APP_TAGLINE)
        tagline.setObjectName("brandSub")
        tagline.setWordWrap(True)
        tagline.setStyleSheet(f"color: {PALETTE['muted']}; font-size: 10.5px; padding: 8px 2px 10px 2px;")
        side_layout.addWidget(tagline)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("sidebarList")
        self.nav_list.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        for key, title, tip in NAV_ITEMS:
            item = QListWidgetItem(title)
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setToolTip(tip)
            item.setSizeHint(QSize(200, 38))
            self.nav_list.addItem(item)
        side_layout.addWidget(self.nav_list, 1)

        footer = QFrame()
        footer.setObjectName("subCard")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(10, 8, 10, 8)
        footer_layout.setSpacing(2)
        self.sidebar_status = QLabel(f"v{APP_VERSION} · local, offline")
        self.sidebar_status.setStyleSheet("font-weight: 700; font-size: 11.5px;")
        self.sidebar_model = QLabel("")
        self.sidebar_model.setWordWrap(True)
        self.sidebar_model.setStyleSheet(f"color: {PALETTE['muted']}; font-size: 10.5px;")
        footer_layout.addWidget(self.sidebar_status)
        footer_layout.addWidget(self.sidebar_model)
        side_layout.addWidget(footer)
        layout.addWidget(self.sidebar)

        # ---- stacked pages ---------------------------------------------------
        self.stack = QStackedWidget()
        self.pages: dict[str, QWidget] = {}
        for key in NAV_KEYS:
            page = PAGE_CLASSES[key](self.state)
            relax_wrapped_labels(page)
            if hasattr(page, "navigate_requested"):
                page.navigate_requested.connect(self.navigate)
            self.pages[key] = page
            self.stack.addWidget(page)
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(central)

        # ---- status bar ------------------------------------------------------
        self.status_label = QLabel("Ready.")
        self.status_label.setStyleSheet(f"color: {PALETTE['muted']}; padding: 0 8px;")
        self.statusBar().addWidget(self.status_label, 1)
        self.provenance_label = QLabel("MEASURED · CALCULATED · AI-PREDICTED · SIMULATED · NOT AVAILABLE")
        self.provenance_label.setStyleSheet(f"color: {PALETTE['muted']}; font-size: 11px; padding: 0 8px;")
        self.statusBar().addPermanentWidget(self.provenance_label)

        # ---- signals ---------------------------------------------------------
        self.nav_list.currentRowChanged.connect(self._on_nav_changed)
        self.state.status_message.connect(self._on_status_message)
        self.state.dataset_changed.connect(self._update_sidebar_status)
        self.state.sim_state.connect(lambda _s: self._update_sidebar_status())
        self.state.predictions_changed.connect(self._update_sidebar_status)
        self._update_sidebar_status()

        # ---- restore session -------------------------------------------------
        if restore_session:
            try:
                self.state.load_last_dataset()
            except Exception as exc:  # noqa: BLE001
                self._on_status_message(f"Could not restore the last dataset: {exc}")
        last_page = self.state.settings.get("last_page", "overview")
        if isinstance(last_page, int):
            key = NAV_KEYS[last_page] if 0 <= last_page < len(NAV_KEYS) else "overview"
        else:
            key = last_page if last_page in NAV_KEYS else "overview"
        self.navigate(key)

    # ------------------------------------------------------------------ nav
    def current_key(self) -> str:
        return NAV_KEYS[max(self.nav_list.currentRow(), 0)]

    def current_page(self) -> QWidget:
        return self.stack.currentWidget()

    def navigate(self, key: str) -> None:
        if key not in NAV_KEYS:
            return
        row = NAV_KEYS.index(key)
        if self.nav_list.currentRow() != row:
            self.nav_list.setCurrentRow(row)
        else:
            self.stack.setCurrentIndex(row)
            page = self.pages[key]
            if hasattr(page, "on_show"):
                page.on_show()

    def _on_nav_changed(self, row: int) -> None:
        if row < 0 or row >= len(NAV_KEYS):
            return
        self.stack.setCurrentIndex(row)
        key = NAV_KEYS[row]
        page = self.pages[key]
        if hasattr(page, "on_show"):
            try:
                page.on_show()
            except Exception as exc:  # noqa: BLE001
                self._on_status_message(f"Page '{key}' refresh error: {exc}")
        self.state.settings["last_page"] = key
        self._update_sidebar_status()

    # ------------------------------------------------------------------ status
    def _update_sidebar_status(self) -> None:
        trained = self.state.models.trained_subsets()
        ds = self.state.dataset
        sim_state = self.state.sim.state
        lines = [
            f"AI models: {', '.join(trained) if trained else 'none trained'}",
            f"Dataset: {ds.name if ds is not None else 'none'}",
            f"Simulation: {sim_state.upper()}",
        ]
        self.sidebar_model.setText("\n".join(lines))

    def _on_status_message(self, message: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.status_label.setText(f"[{stamp}] {message}")
        self.statusBar().showMessage(message, 8000)

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:  # noqa: N802
        if not self._closing:
            self._closing = True
            try:
                self.state.settings["last_page"] = self.current_key()
                self.state.shutdown()
            except Exception:  # noqa: BLE001
                pass
        event.accept()
