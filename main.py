"""AERO-TWIN AI application entry point.

Usage:
    python main.py

The GUI is a PySide6 desktop application.  Set ``AERO_TWIN_HEADLESS=1`` to run
with the Qt ``offscreen`` platform plugin (used by the automated tests).
"""
from __future__ import annotations

import sys


def main() -> int:
    from config.settings import APP_FULL_NAME, APP_NAME, APP_ORGANISATION, APP_VERSION, set_qt_environment

    set_qt_environment()

    from PySide6.QtWidgets import QApplication

    from dashboard.app_state import AppState
    from dashboard.main_window import MainWindow
    from dashboard.theme import apply_theme

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName(APP_ORGANISATION)
    apply_theme(app)

    state = AppState()
    window = MainWindow(state)
    window.show()
    state.start()
    state.notify(f"{APP_NAME} {APP_VERSION} ready — {APP_FULL_NAME}")
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
