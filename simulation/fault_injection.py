"""Fault-injection helpers and scenario definitions (all faults are SIMULATED)."""
from __future__ import annotations

from dataclasses import dataclass, field

from core.degradation_model import FAULT_LIBRARY, DegradationModel

# Faults that only affect virtual sensor readings, not the gas path.
MEASUREMENT_FAULTS = ("sensor_drift", "sensor_noise", "temperature_anomaly")
THERMODYNAMIC_FAULTS = (
    "compressor_efficiency", "fan_efficiency", "turbine_efficiency",
    "fuel_consumption", "pressure_loss",
)

FAULT_CHOICES: list[tuple[str, str]] = [("healthy", "Healthy engine (no fault)")] + [
    (key, meta["label"]) for key, meta in FAULT_LIBRARY.items() if key != "healthy"
]

SEVERITY_LABELS: dict[float, str] = {
    0.0: "none", 0.25: "minor", 0.5: "moderate", 0.75: "major", 1.0: "severe",
}


@dataclass
class FaultInjection:
    fault: str
    severity: float = 0.0
    enabled: bool = True

    def __post_init__(self) -> None:
        if self.fault not in FAULT_LIBRARY:
            raise KeyError(f"unknown fault '{self.fault}'")
        if not 0.0 <= self.severity <= 1.0:
            raise ValueError("severity must be in [0, 1]")

    @property
    def label(self) -> str:
        return FAULT_LIBRARY[self.fault]["label"]

    @property
    def kind(self) -> str:
        return FAULT_LIBRARY[self.fault]["kind"]

    @property
    def severity_label(self) -> str:
        nearest = min(SEVERITY_LABELS, key=lambda k: abs(k - self.severity))
        return SEVERITY_LABELS[nearest]

    def describe(self) -> str:
        return f"{self.label} at {self.severity * 100:.0f} % severity ({self.severity_label})"


def inject_fault(degradation: DegradationModel, fault: str, severity: float) -> None:
    """Inject (or update) one fault on a degradation model."""
    if fault == "healthy":
        degradation.clear()
        return
    if severity <= 0.0:
        degradation.faults.pop(fault, None)
        return
    degradation.set_fault(fault, severity)


def clear_faults(degradation: DegradationModel) -> None:
    degradation.clear()


def faults_as_text(faults: list[FaultInjection]) -> str:
    active = [f for f in faults if f.enabled and f.severity > 0]
    if not active:
        return "Healthy (no fault injected)"
    return "; ".join(f.describe() for f in active)


@dataclass
class Scenario:
    """A named, reproducible simulation scenario. Always SIMULATED."""

    key: str
    name: str
    description: str
    faults: dict[str, float] = field(default_factory=dict)
    t4_target_k: float = 1680.0
    n1_target_pct: float = 88.0
    preset: str = "Cruise (35,000 ft, M 0.80)"
    builtin: bool = True

    @property
    def is_healthy(self) -> bool:
        return not any(sev > 0 for sev in self.faults.values())

    def fault_text(self) -> str:
        if self.is_healthy:
            return "No fault"
        return ", ".join(
            f"{FAULT_LIBRARY[k]['label']} {v * 100:.0f} %" for k, v in self.faults.items() if v > 0
        )

    def to_dict(self) -> dict:
        return {
            "key": self.key, "name": self.name, "description": self.description,
            "faults": dict(self.faults), "t4_target_k": self.t4_target_k,
            "n1_target_pct": self.n1_target_pct, "preset": self.preset, "builtin": self.builtin,
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "Scenario":
        return cls(
            key=str(payload["key"]), name=str(payload.get("name", payload["key"])),
            description=str(payload.get("description", "")),
            faults={str(k): float(v) for k, v in payload.get("faults", {}).items()},
            t4_target_k=float(payload.get("t4_target_k", 1680.0)),
            n1_target_pct=float(payload.get("n1_target_pct", 88.0)),
            preset=str(payload.get("preset", "Cruise (35,000 ft, M 0.80)")),
            builtin=bool(payload.get("builtin", False)),
        )
