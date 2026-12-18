"""Interactive controller for the Engine Digital Twin page.

The controller owns a :class:`TwinEngine` and exposes thread-agnostic methods
the GUI calls on user interaction.  All values are SIMULATED / CALCULATED.
"""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QObject, Signal

from core.degradation_model import FAULT_LIBRARY, FAULT_ORDER
from core.engine_model import EngineLimitError
from digital_twin.twin_engine import TwinEngine, default_controls
from digital_twin.twin_state import TwinControls, TwinSnapshot


def manual_fault_controls(engine, severity: float, fault: str = "compressor_efficiency") -> dict[str, float]:
    """Translate a severity slider into manual efficiency multipliers (legacy helper)."""
    severity = min(max(float(severity), 0.0), 1.0)
    if fault == "compressor_efficiency":
        return {"compressor_efficiency_mult": 1.0 - 0.30 * severity}
    if fault == "turbine_efficiency":
        return {"compressor_efficiency_mult": 0.92, "turbine_efficiency_mult": 1.0 - 0.20 * severity}
    return {"compressor_efficiency_mult": 1.0 - 0.15 * severity}


class TwinController(QObject):
    """Holds the interactive digital twin state and emits snapshots."""

    snapshot_changed = Signal(object)
    error_occurred = Signal(str)

    def __init__(self, engine_config: dict[str, Any] | None = None, seed: int = 42, parent=None):
        super().__init__(parent)
        self.twin = TwinEngine(engine_config, seed=seed)
        self.engine = self.twin.engine
        self.limits = self.twin.limits
        self.controls: TwinControls = default_controls(self.engine)
        self.last_snapshot: TwinSnapshot | None = None
        self._tick = 0
        self.refresh()

    # ------------------------------------------------------------------ state
    def refresh(self) -> TwinSnapshot | None:
        """Recompute the twin at the current controls (no time advance)."""
        try:
            snapshot = self.twin.compute(self.controls, time_s=float(self._tick), cycle=self._tick)
        except EngineLimitError as exc:
            self.error_occurred.emit(str(exc))
            return self.last_snapshot
        self.last_snapshot = snapshot
        self.snapshot_changed.emit(snapshot)
        return snapshot

    def reset(self) -> TwinSnapshot | None:
        self.twin.reset()
        self.controls = default_controls(self.engine)
        self._tick = 0
        return self.refresh()

    def _clip(self, value: float, key_low: str, key_high: str, default_low: float, default_high: float) -> float:
        low = float(self.limits.get(key_low, default_low))
        high = float(self.limits.get(key_high, default_high))
        return float(min(max(float(value), low), high))

    def set_controls(self, **changes: Any) -> TwinSnapshot | None:
        """Update controls with clamping; recomputes and emits a snapshot."""
        allowed = set(TwinControls.__dataclass_fields__.keys())
        updates: dict[str, Any] = {}
        for key in changes:
            if key not in allowed:
                raise TypeError(f"unknown twin control '{key}'")
        if "n1_target_pct" in changes:
            updates["n1_target_pct"] = self._clip(changes["n1_target_pct"], "n1_pct_min", "n1_pct_max", 25.0, 105.0)
        if "altitude_m" in changes:
            updates["altitude_m"] = self._clip(changes["altitude_m"], "altitude_m_min", "altitude_m_max", -500.0, 12500.0)
            if "ambient_pressure_pa" not in changes:
                updates["ambient_pressure_pa"] = None
        if "mach" in changes:
            updates["mach"] = self._clip(changes["mach"], "mach_min", "mach_max", 0.0, 0.9)
        if "isa_deviation_k" in changes:
            updates["isa_deviation_k"] = self._clip(changes["isa_deviation_k"], "isa_deviation_min", "isa_deviation_max", -40.0, 40.0)
        if "ambient_temperature_k" in changes:
            value = changes["ambient_temperature_k"]
            updates["ambient_temperature_k"] = None if value is None else self._clip(
                value, "ambient_temperature_K_min", "ambient_temperature_K_max", 200.0, 330.0
            )
        if "ambient_pressure_pa" in changes:
            value = changes["ambient_pressure_pa"]
            updates["ambient_pressure_pa"] = None if value is None else self._clip(
                value, "ambient_pressure_Pa_min", "ambient_pressure_Pa_max", 16000.0, 110000.0
            )
        if "t4_target_k" in changes:
            updates["t4_target_k"] = self._clip(
                changes["t4_target_k"], "turbine_inlet_temperature_min_K", "turbine_inlet_temperature_max_K", 900.0, 1850.0
            )
        if "fuel_flow_kg_s" in changes:
            updates["fuel_flow_kg_s"] = self._clip(
                changes["fuel_flow_kg_s"], "fuel_flow_kg_s_min", "fuel_flow_kg_s_max", 0.05, 2.0
            )
        if "compressor_efficiency_mult" in changes:
            updates["compressor_efficiency_mult"] = self._clip(
                changes["compressor_efficiency_mult"], "compressor_efficiency_min", "compressor_efficiency_max", 0.70, 1.0
            )
        if "turbine_efficiency_mult" in changes:
            updates["turbine_efficiency_mult"] = self._clip(
                changes["turbine_efficiency_mult"], "turbine_efficiency_min", "turbine_efficiency_max", 0.70, 1.0
            )
        if "auto_fuel" in changes:
            updates["auto_fuel"] = bool(changes["auto_fuel"])
        from dataclasses import replace

        self.controls = replace(self.controls, **updates)
        return self.refresh()

    # ------------------------------------------------------------------ faults
    def set_fault(self, fault: str, severity: float) -> TwinSnapshot | None:
        if fault not in FAULT_LIBRARY:
            raise KeyError(f"unknown fault '{fault}'")
        if fault == "healthy":
            self.twin.clear_faults()
        else:
            self.twin.set_fault(fault, float(severity))
        return self.refresh()

    def set_fault_severity(self, fault: str, severity: float) -> TwinSnapshot | None:
        """Convenience used by sweep sliders."""
        return self.set_fault(fault, severity)

    def clear_faults(self) -> TwinSnapshot | None:
        self.twin.clear_faults()
        return self.refresh()

    def fault_library_rows(self) -> list[dict[str, Any]]:
        return [
            {
                "key": key,
                "label": FAULT_LIBRARY[key]["label"],
                "kind": FAULT_LIBRARY[key]["kind"],
                "description": FAULT_LIBRARY[key].get("description", ""),
            }
            for key in FAULT_ORDER
        ]
