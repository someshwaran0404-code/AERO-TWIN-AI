"""Scenario library: built-in and user-saved fault scenarios (all SIMULATED)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from config.settings import PROCESSED_DATA_DIR, load_json, save_json
from simulation.fault_injection import Scenario

SCENARIOS_PATH = PROCESSED_DATA_DIR / "scenarios.json"

_CRUISE = "Cruise (35,000 ft, M 0.80)"

BUILTIN_SCENARIOS: list[Scenario] = [
    Scenario(
        key="healthy", name="Healthy engine", builtin=True,
        description="Reference cruise point with no injected fault.",
        faults={}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="compressor_degradation", name="HPC efficiency degradation", builtin=True,
        description="High-pressure compressor isentropic efficiency falls (fouling / erosion).",
        faults={"compressor_efficiency": 0.70}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="turbine_degradation", name="Turbine efficiency degradation", builtin=True,
        description="HPT and LPT isentropic efficiencies fall (hot-section distress).",
        faults={"turbine_efficiency": 0.70}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="fuel_consumption", name="Increased fuel consumption", builtin=True,
        description="Combustor efficiency loss: more fuel for the same temperature rise.",
        faults={"fuel_consumption": 0.80}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="pressure_loss", name="Combustor pressure loss", builtin=True,
        description="Combustor total-pressure loss increases above the design value.",
        faults={"pressure_loss": 0.80}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="egt_temperature_anomaly", name="EGT temperature anomaly", builtin=True,
        description="Positive EGT indication bias representing a hot-section temperature anomaly.",
        faults={"temperature_anomaly": 0.75}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="sensor_drift", name="EGT sensor drift", builtin=True,
        description="EGT indication drifts upward over time (measurement-only fault).",
        faults={"sensor_drift": 1.0}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="sensor_noise", name="Sensor noise", builtin=True,
        description="Broadband noise on the virtual sensor measurements (measurement-only fault).",
        faults={"sensor_noise": 1.0}, t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
    Scenario(
        key="multiple_degradation", name="Multiple simultaneous degradations", builtin=True,
        description="Compressor, turbine, fuel consumption, pressure loss and sensor noise together.",
        faults={
            "compressor_efficiency": 0.60, "turbine_efficiency": 0.50,
            "fuel_consumption": 0.40, "pressure_loss": 0.30, "sensor_noise": 0.30,
        },
        t4_target_k=1680.0, n1_target_pct=88.0, preset=_CRUISE,
    ),
]


class ScenarioManager:
    """Provides built-in scenarios plus user-saved scenarios (JSON, non-destructive)."""

    def __init__(self, path: Path | None = None):
        self.path = Path(path or SCENARIOS_PATH)
        self._custom: list[Scenario] = []
        self._load()

    def _load(self) -> None:
        self._custom = []
        if self.path.exists():
            try:
                payload = load_json(self.path)
                for item in payload.get("scenarios", []):
                    scenario = Scenario.from_dict(item)
                    scenario.builtin = False
                    self._custom.append(scenario)
            except Exception:  # noqa: BLE001
                self._custom = []

    def presets(self) -> list[Scenario]:
        return list(BUILTIN_SCENARIOS)

    def custom(self) -> list[Scenario]:
        return list(self._custom)

    def all(self) -> list[Scenario]:
        return self.presets() + self.custom()

    def get(self, key: str) -> Scenario:
        for scenario in self.all():
            if scenario.key == key:
                return scenario
        raise KeyError(f"unknown scenario '{key}'")

    def save_custom(
        self,
        name: str,
        faults: dict[str, float],
        t4_target_k: float = 1680.0,
        n1_target_pct: float = 88.0,
        preset: str = _CRUISE,
        description: str = "User-saved custom scenario.",
    ) -> Scenario:
        clean = "".join(ch if ch.isalnum() else "_" for ch in name.strip().lower()).strip("_") or "scenario"
        key = f"custom_{clean}"
        existing = {s.key for s in BUILTIN_SCENARIOS}
        if key in existing:
            key = f"custom_user_{clean}"
        scenario = Scenario(
            key=key, name=name.strip() or "Custom scenario", description=description,
            faults={k: float(v) for k, v in faults.items() if float(v) > 0},
            t4_target_k=float(t4_target_k), n1_target_pct=float(n1_target_pct),
            preset=preset, builtin=False,
        )
        self._custom = [s for s in self._custom if s.key != key] + [scenario]
        self._persist()
        return scenario

    def delete_custom(self, key: str) -> bool:
        before = len(self._custom)
        self._custom = [s for s in self._custom if s.key != key]
        if len(self._custom) != before:
            self._persist()
            return True
        return False

    def _persist(self) -> None:
        save_json(self.path, {"scenarios": [s.to_dict() for s in self._custom]})

    def reload(self) -> None:
        self._load()

    def table_rows(self) -> list[dict[str, Any]]:
        return [
            {
                "key": s.key, "name": s.name, "kind": "built-in" if s.builtin else "custom",
                "faults": s.fault_text(), "t4_target_k": s.t4_target_k,
                "n1_target_pct": s.n1_target_pct, "flight": s.preset, "description": s.description,
            }
            for s in self.all()
        ]


def apply_scenario(scenario: Scenario, simulation_engine) -> None:
    """Apply a scenario to a SimulationEngine (controls, faults and T4 target)."""
    simulation_engine.set_controls(
        n1_target_pct=scenario.n1_target_pct,
        t4_target_k=scenario.t4_target_k,
        auto_fuel=True,
        flight_preset=scenario.preset,
        compressor_efficiency_mult=1.0,
        turbine_efficiency_mult=1.0,
    )
    simulation_engine.clear_faults()
    for fault, severity in scenario.faults.items():
        simulation_engine.set_fault(fault, severity)
