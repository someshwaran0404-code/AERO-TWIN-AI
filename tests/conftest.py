"""Shared pytest fixtures.

The Qt environment is forced to the offscreen platform *before* PySide6 is
imported so the GUI smoke tests can run headless.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("AERO_TWIN_HEADLESS", "1")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pytest  # noqa: E402

from config.settings import load_engine_config, nasa_dataset_available  # noqa: E402


@pytest.fixture(scope="session")
def engine():
    """Reference REF-TF-01 engine built from config/engine_config.json."""
    from core.engine_model import EngineModel

    return EngineModel(load_engine_config())


@pytest.fixture(scope="session")
def fd001_test():
    """Real NASA C-MAPSS FD001 official test split (skipped when absent)."""
    if not nasa_dataset_available("FD001"):
        pytest.skip("NASA C-MAPSS data is not available in data/raw/CMAPSS")
    from data_engine.dataset_loader import load_nasa_dataset

    return load_nasa_dataset("FD001", "test")


@pytest.fixture(scope="session")
def model_manager():
    from ml.model_manager import ModelManager

    return ModelManager()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
