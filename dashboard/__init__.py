"""PySide6 dashboard package for AERO-TWIN AI."""
from __future__ import annotations

__all__ = ["AppState", "MainWindow"]


def __getattr__(name: str):
    # Lazy imports keep `dashboard.theme` and individual widgets usable without
    # constructing the full application state.
    if name == "AppState":
        from dashboard.app_state import AppState

        return AppState
    if name == "MainWindow":
        from dashboard.main_window import MainWindow

        return MainWindow
    raise AttributeError(name)
