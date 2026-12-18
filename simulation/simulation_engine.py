"""Deterministic, Qt-independent real-time turbofan simulation engine.

The engine integrates first-order spool dynamics, evaluates the thermodynamic
digital twin at a controlled time step and records a simulated time history.
One "simulated cycle" equals one second of simulation time.
"""
from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd

from config.settings import (
    DEFAULT_SIM_DT_S,
    DEFAULT_SPOOL_TIME_CONSTANT_S,
    MAX_SIM_LOG_ROWS,
    load_engine_config,
)
from core.engine_model import EngineLimitError
from digital_twin.twin_engine import TwinEngine, default_controls
from digital_twin.twin_state import TwinControls, TwinSnapshot
from simulation.operating_conditions import FLIGHT_PRESETS

LOG_COLUMNS = [
    "time_s", "cycle", "n1_pct", "n2_pct", "n1_rpm", "n2_rpm", "thrust_kn", "fuel_flow_kg_s",
    "tsfc", "egt_k", "t3_k", "t4_k", "t45_k", "t5_k", "p3_kpa", "p5_kpa", "opr",
    "eta_thermal", "eta_propulsive", "eta_overall", "health_index", "health_status",
    "thrust_delta_pct", "egt_delta_k", "tsfc_delta_pct", "faults", "flags",
]


class SimulationEngine:
    """Real-time simulation with spool dynamics and injectable degradation."""

    CYCLE_PERIOD_S = 1.0

    def __init__(
        self,
        engine_config: dict[str, Any] | None = None,
        seed: int = 42,
        spool_tau_s: float = DEFAULT_SPOOL_TIME_CONSTANT_S,
        dt_s: float = DEFAULT_SIM_DT_S,
    ):
        self.config = engine_config or load_engine_config()
        self.twin = TwinEngine(self.config, seed=seed)
        self.limits = self.twin.limits
        self.spool_tau_s = float(spool_tau_s)
        self.dt_s = float(dt_s)
        self.initial_controls = default_controls(self.twin.engine)
        self.controls: TwinControls = self.initial_controls
        self.n1_actual: float = self.initial_controls.n1_target_pct
        self.sim_time_s: float = 0.0
        self.cycle: int = 0
        self._cycle_accum: float = 0.0
        self.running: bool = False
        self.session_active: bool = False
        self.log: list[dict[str, Any]] = []
        self.log_truncated: bool = False
        self.last_snapshot: TwinSnapshot | None = None
        self.last_error: str | None = None
        self.preview()

    # ------------------------------------------------------------- run control
    def begin_run(self) -> TwinSnapshot:
        """Start a fresh run: reset simulated time/log, keep controls and faults."""
        self.sim_time_s = 0.0
        self.cycle = 0
        self._cycle_accum = 0.0
        self.log = []
        self.log_truncated = False
        self.n1_actual = float(self.controls.n1_target_pct)
        self.twin.degradation.drift_accumulated_k = 0.0
        self.twin.degradation.elapsed_s = 0.0
        self.running = True
        self.session_active = True
        self.last_error = None
        return self.preview(record_log=True)

    def pause(self) -> None:
        self.running = False

    def resume(self) -> None:
        if self.session_active:
            self.running = True

    def stop(self) -> None:
        self.running = False
        self.session_active = False

    def reset(self) -> TwinSnapshot:
        """Full reset: controls, faults, spool state, time and log."""
        self.running = False
        self.session_active = False
        self.twin.reset()
        self.controls = self.initial_controls
        self.n1_actual = float(self.controls.n1_target_pct)
        self.sim_time_s = 0.0
        self.cycle = 0
        self._cycle_accum = 0.0
        self.log = []
        self.log_truncated = False
        self.last_error = None
        return self.preview()

    # ---------------------------------------------------------------- stepping
    def advance(self, dt_s: float) -> TwinSnapshot | None:
        """Advance the simulation by ``dt_s`` seconds when running."""
        if not self.running:
            return self.last_snapshot
        dt = max(float(dt_s), 0.0)
        if dt == 0.0:
            return self.last_snapshot
        try:
            tau = max(self.spool_tau_s, 1.0e-3)
            alpha = 1.0 - math.exp(-dt / tau)
            self.n1_actual += (float(self.controls.n1_target_pct) - self.n1_actual) * alpha
            self.twin.step_degradation(dt)
            self.sim_time_s += dt
            self._cycle_accum += dt
            while self._cycle_accum >= self.CYCLE_PERIOD_S:
                self.cycle += 1
                self._cycle_accum -= self.CYCLE_PERIOD_S
            snapshot = self.twin.compute(
                self.controls, n1_pct_actual=self.n1_actual, time_s=self.sim_time_s, cycle=self.cycle
            )
        except EngineLimitError as exc:  # keep the last valid snapshot and stop safely
            self.last_error = str(exc)
            self.running = False
            return self.last_snapshot
        self.last_snapshot = snapshot
        self.last_error = None
        self._append_log(snapshot)
        return snapshot

    def preview(self, record_log: bool = False) -> TwinSnapshot:
        """Evaluate the current controls without advancing time."""
        try:
            snapshot = self.twin.compute(
                self.controls, n1_pct_actual=self.n1_actual, time_s=self.sim_time_s, cycle=self.cycle
            )
        except EngineLimitError as exc:
            self.last_error = str(exc)
            if self.last_snapshot is not None:
                return self.last_snapshot
            raise
        self.last_snapshot = snapshot
        self.last_error = None
        if record_log:
            self._append_log(snapshot)
        return snapshot

    # ------------------------------------------------------------------ logging
    def _append_log(self, snapshot: TwinSnapshot) -> None:
        if len(self.log) >= MAX_SIM_LOG_ROWS:
            self.log_truncated = True
            return
        r = snapshot.result
        self.log.append(
            {
                "time_s": snapshot.time_s,
                "cycle": snapshot.cycle,
                "n1_pct": snapshot.n1_pct_actual,
                "n2_pct": r.n2_pct,
                "n1_rpm": r.n1_rpm,
                "n2_rpm": r.n2_rpm,
                "thrust_kn": r.thrust_kn,
                "fuel_flow_kg_s": r.m_fuel_kg_s,
                "tsfc": r.tsfc_g_per_kn_s,
                "egt_k": r.egt_k,
                "t3_k": r.t3_k,
                "t4_k": r.t4_k,
                "t45_k": r.t45_k,
                "t5_k": r.t5_k,
                "p3_kpa": r.p3_pa / 1000.0,
                "p5_kpa": r.p5_pa / 1000.0,
                "opr": r.overall_pressure_ratio,
                "eta_thermal": r.eta_thermal,
                "eta_propulsive": np.nan if r.eta_propulsive is None else r.eta_propulsive,
                "eta_overall": np.nan if r.eta_overall is None else r.eta_overall,
                "health_index": snapshot.health_index,
                "health_status": snapshot.health_status,
                "thrust_delta_pct": np.nan if snapshot.thrust_delta_pct is None else snapshot.thrust_delta_pct,
                "egt_delta_k": np.nan if snapshot.egt_delta_k is None else snapshot.egt_delta_k,
                "tsfc_delta_pct": np.nan if snapshot.tsfc_delta_pct is None else snapshot.tsfc_delta_pct,
                "faults": " | ".join(snapshot.fault_labels),
                "flags": " | ".join(snapshot.flags),
            }
        )

    def log_frame(self) -> pd.DataFrame:
        if not self.log:
            return pd.DataFrame(columns=LOG_COLUMNS)
        return pd.DataFrame(self.log, columns=LOG_COLUMNS)

    # ----------------------------------------------------------------- controls
    def _clip(self, value: float, low: float, high: float) -> float:
        return float(min(max(float(value), low), high))

    def set_controls(
        self,
        *,
        flight_preset: str | None = None,
        **changes: Any,
    ) -> TwinControls:
        """Update simulation controls with range limiting.

        Accepted keywords: n1_target_pct, altitude_m, mach, isa_deviation_k,
        ambient_temperature_k, ambient_pressure_pa, auto_fuel, t4_target_k,
        fuel_flow_kg_s, compressor_efficiency_mult, turbine_efficiency_mult.
        Changing altitude or ISA deviation clears ambient overrides unless new
        ambient values are supplied in the same call.
        """
        lim = self.limits
        current = self.controls
        updates: dict[str, Any] = {}
        if flight_preset is not None:
            if flight_preset not in FLIGHT_PRESETS:
                raise KeyError(f"unknown flight preset '{flight_preset}'")
            preset = FLIGHT_PRESETS[flight_preset]
            updates["altitude_m"] = preset["altitude_m"]
            updates["mach"] = preset["mach"]
            updates["isa_deviation_k"] = preset["isa_deviation_k"]
            updates["ambient_temperature_k"] = None
            updates["ambient_pressure_pa"] = None

        if "altitude_m" in changes:
            updates["altitude_m"] = self._clip(changes["altitude_m"], lim.get("altitude_m_min", -500.0), lim.get("altitude_m_max", 12500.0))
            if "ambient_pressure_pa" not in changes:
                updates["ambient_pressure_pa"] = None
        if "mach" in changes:
            updates["mach"] = self._clip(changes["mach"], lim.get("mach_min", 0.0), lim.get("mach_max", 0.9))
        if "isa_deviation_k" in changes:
            updates["isa_deviation_k"] = self._clip(changes["isa_deviation_k"], -40.0, 40.0)
            if "ambient_temperature_k" not in changes:
                updates["ambient_temperature_k"] = None
        if "ambient_temperature_k" in changes:
            value = changes["ambient_temperature_k"]
            updates["ambient_temperature_k"] = None if value is None else self._clip(value, lim.get("ambient_temperature_K_min", 200.0), lim.get("ambient_temperature_K_max", 330.0))
        if "ambient_pressure_pa" in changes:
            value = changes["ambient_pressure_pa"]
            updates["ambient_pressure_pa"] = None if value is None else self._clip(value, lim.get("ambient_pressure_Pa_min", 16000.0), lim.get("ambient_pressure_Pa_max", 110000.0))
        if "n1_target_pct" in changes:
            updates["n1_target_pct"] = self._clip(changes["n1_target_pct"], lim.get("n1_pct_min", 25.0), lim.get("n1_pct_max", 105.0))
        if "auto_fuel" in changes:
            updates["auto_fuel"] = bool(changes["auto_fuel"])
        if "t4_target_k" in changes:
            updates["t4_target_k"] = self._clip(changes["t4_target_k"], lim.get("turbine_inlet_temperature_min_K", 900.0), lim.get("turbine_inlet_temperature_max_K", 1850.0))
        if "fuel_flow_kg_s" in changes:
            updates["fuel_flow_kg_s"] = self._clip(changes["fuel_flow_kg_s"], lim.get("fuel_flow_kg_s_min", 0.05), lim.get("fuel_flow_kg_s_max", 2.0))
        if "compressor_efficiency_mult" in changes:
            updates["compressor_efficiency_mult"] = self._clip(changes["compressor_efficiency_mult"], lim.get("compressor_efficiency_min", 0.70), lim.get("compressor_efficiency_max", 1.0))
        if "turbine_efficiency_mult" in changes:
            updates["turbine_efficiency_mult"] = self._clip(changes["turbine_efficiency_mult"], lim.get("turbine_efficiency_min", 0.70), lim.get("turbine_efficiency_max", 1.0))

        unknown = set(changes) - {
            "n1_target_pct", "altitude_m", "mach", "isa_deviation_k", "ambient_temperature_k",
            "ambient_pressure_pa", "auto_fuel", "t4_target_k", "fuel_flow_kg_s",
            "compressor_efficiency_mult", "turbine_efficiency_mult",
        }
        if unknown:
            raise TypeError(f"unknown control field(s): {sorted(unknown)}")
        self.controls = replace(current, **updates)
        return self.controls

    def set_fault(self, fault: str, severity: float) -> None:
        self.twin.set_fault(fault, severity)

    def clear_faults(self) -> None:
        self.twin.clear_faults()

    # ------------------------------------------------------------------ queries
    def ambient_summary(self) -> dict[str, float]:
        snap = self.last_snapshot
        if snap is None:
            return {}
        r = snap.result
        return {
            "ambient_temperature_k": r.t_amb_k,
            "ambient_pressure_pa": r.p_amb_kpa * 1000.0,
            "total_temperature_k": r.t0_k,
            "total_pressure_pa": r.p0_pa,
            "flight_velocity_m_s": r.flight_velocity_m_s,
        }
