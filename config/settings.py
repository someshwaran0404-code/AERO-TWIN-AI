"""Global application settings and filesystem layout for AERO-TWIN AI.

All paths are derived from the project root so the application can be moved
without editing source code.  Nothing in this module imports Qt or heavy
libraries, which keeps it safe to import from tests and CLI tools.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------
# Identity
# --------------------------------------------------------------------------
APP_NAME = "AERO-TWIN AI"
APP_FULL_NAME = (
    "Universal Turbofan Engine Digital Twin, AI-Based Predictive Maintenance "
    "and Real-Time Performance Monitoring System"
)
APP_VERSION = "1.0.0"
APP_ORGANISATION = "AERO-TWIN Engineering"
APP_TAGLINE = "Turbofan digital twin  |  Thermodynamics  |  Predictive maintenance"

PROJECT_ROOT = Path(__file__).resolve().parent.parent

CONFIG_DIR = PROJECT_ROOT / "config"
DATA_DIR = PROJECT_ROOT / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
SAMPLE_DATA_DIR = DATA_DIR / "sample"
MODELS_DIR = DATA_DIR / "models"
REPORTS_DIR = PROJECT_ROOT / "reports"
OUTPUT_DIR = PROJECT_ROOT / "output"
DOCS_DIR = PROJECT_ROOT / "docs"
NASA_DIR = RAW_DATA_DIR / "CMAPSS"

ENGINE_CONFIG_PATH = CONFIG_DIR / "engine_config.json"
SENSOR_CONFIG_PATH = CONFIG_DIR / "sensor_config.json"
USER_SETTINGS_PATH = CONFIG_DIR / "user_settings.json"
MODEL_REGISTRY_PATH = MODELS_DIR / "model_registry.json"
METRICS_PATH = MODELS_DIR / "training_metrics.json"

for _directory in (
    PROCESSED_DATA_DIR,
    MODELS_DIR,
    SAMPLE_DATA_DIR,
    OUTPUT_DIR,
    NASA_DIR,
):
    _directory.mkdir(parents=True, exist_ok=True)


class DataOrigin(str, Enum):
    """Provenance tag attached to every value shown in the UI or reports."""

    MEASURED = "MEASURED"
    CALCULATED = "CALCULATED"
    PREDICTED = "AI-PREDICTED"
    SIMULATED = "SIMULATED"
    NOT_AVAILABLE = "NOT AVAILABLE"


class DatasetKind(str, Enum):
    NASA_CMAPSS = "NASA C-MAPSS"
    CUSTOM = "Custom upload"
    SYNTHETIC = "Synthetic simulation"


@dataclass(frozen=True)
class NasaSubset:
    """Static description of one NASA C-MAPSS subset (official readme)."""

    subset_id: str
    train_file: str
    test_file: str
    rul_file: str
    conditions: str
    fault_modes: str
    train_engines: int
    test_engines: int
    description: str

    @property
    def train_path(self) -> Path:
        return NASA_DIR / self.train_file

    @property
    def test_path(self) -> Path:
        return NASA_DIR / self.test_file

    @property
    def rul_path(self) -> Path:
        return NASA_DIR / self.rul_file


# Values transcribed from the NASA C-MAPSS readme.txt supplied with the data.
NASA_SUBSETS: dict[str, NasaSubset] = {
    "FD001": NasaSubset(
        "FD001", "train_FD001.txt", "test_FD001.txt", "RUL_FD001.txt",
        "ONE (Sea Level)", "ONE (HPC Degradation)", 100, 100,
        "Single operating condition, single fault mode (HPC degradation).",
    ),
    "FD002": NasaSubset(
        "FD002", "train_FD002.txt", "test_FD002.txt", "RUL_FD002.txt",
        "SIX", "ONE (HPC Degradation)", 260, 259,
        "Six operating conditions, single fault mode (HPC degradation).",
    ),
    "FD003": NasaSubset(
        "FD003", "train_FD003.txt", "test_FD003.txt", "RUL_FD003.txt",
        "ONE (Sea Level)", "TWO (HPC, Fan Degradation)", 100, 100,
        "Single operating condition, two fault modes (HPC and fan degradation).",
    ),
    "FD004": NasaSubset(
        "FD004", "train_FD004.txt", "test_FD004.txt", "RUL_FD004.txt",
        "SIX", "TWO (HPC, Fan Degradation)", 248, 249,
        "Six operating conditions, two fault modes (HPC and fan degradation).",
    ),
}

# --------------------------------------------------------------------------
# ML / simulation defaults (documented, not tuned to fake performance)
# --------------------------------------------------------------------------
RUL_CAP = 125                 # conventional C-MAPSS piecewise-linear RUL cap
ROLLING_WINDOW = 5            # cycles used by the rolling feature extractor
VALIDATION_ENGINE_FRACTION = 0.20
RANDOM_SEED = 42

DEFAULT_SIM_DT_S = 0.10       # simulation integration step
DEFAULT_SIM_TICK_MS = 50      # GUI refresh period (decoupled from dt)
DEFAULT_SPOOL_TIME_CONSTANT_S = 2.5
MAX_SIM_LOG_ROWS = 20000

HEALTH_THRESHOLDS = {
    # Rule-based health classification (see docs/AI_METHODOLOGY.md).
    "rul_normal_min": 60.0,
    "rul_warning_min": 20.0,
    # Anomaly score is normalised so 1.0 = 98th percentile of healthy training
    # rows.  Scores above 1.0 raise the anomaly flag; only a severe deviation
    # (>= 1.2) escalates the health class, because elevated scores are common
    # in the second half of a degrading trajectory.
    "anomaly_warning_score": 1.20,
    "anomaly_critical_score": 1.60,
}

DEFAULT_SENSOR_DISPLAY = [
    "T24", "T30", "T50", "P30", "Ps30", "Nf", "Nc", "phi", "BPR", "farB",
]

# Palette shared by Qt stylesheets and matplotlib helpers.
COLORS = {
    "bg": "#0b1220",
    "panel": "#121c2e",
    "panel_alt": "#18243a",
    "border": "#25344f",
    "text": "#e6edf7",
    "muted": "#8fa3bf",
    "accent": "#37c2ff",
    "accent2": "#7cf5c4",
    "ok": "#43d17c",
    "warning": "#f5b642",
    "critical": "#ff5c6c",
    "sim": "#b388ff",
    "measured": "#37c2ff",
    "predicted": "#7cf5c4",
    "calculated": "#f5b642",
}


def load_json(path: Path) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def save_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)


def load_engine_config(path: Path | None = None) -> dict[str, Any]:
    return load_json(path or ENGINE_CONFIG_PATH)


def load_sensor_config(path: Path | None = None) -> dict[str, Any]:
    return load_json(path or SENSOR_CONFIG_PATH)


def nasa_dataset_available(subset_id: str = "FD001") -> bool:
    subset = NASA_SUBSETS.get(subset_id)
    return bool(subset and subset.train_path.exists() and subset.test_path.exists())


def user_settings() -> dict[str, Any]:
    if USER_SETTINGS_PATH.exists():
        try:
            return load_json(USER_SETTINGS_PATH)
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "theme": "dark",
        "sim_speed": 1.0,
        "show_raw_units": True,
        "last_dataset": None,
        "last_page": 0,
    }


def persist_user_settings(payload: dict[str, Any]) -> None:
    save_json(USER_SETTINGS_PATH, payload)


def set_qt_environment() -> None:
    """Keep Qt from trying to use unavailable GPU/desktop features in CI."""
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    if os.environ.get("AERO_TWIN_HEADLESS") == "1":
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
