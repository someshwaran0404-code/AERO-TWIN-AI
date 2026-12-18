"""Synchronisation helpers between the real-time simulation and the twin page.

Two meanings of "synchronisation" are implemented:

* :func:`sync_twin_from_simulation` - copy the live simulation's controls and
  active faults into the interactive :class:`TwinController` so the
  Engine Digital Twin page displays the same operating point as the running
  simulation (the twin then computes its own snapshot).
* :func:`compare_snapshots` - verify that the interactive twin and the
  simulation produce identical thermodynamic results for the same inputs
  (consistency check shown on the page).
"""
from __future__ import annotations

from dataclasses import replace
from typing import Any

from digital_twin.twin_state import TwinControls, TwinSnapshot
from simulation.simulation_engine import SimulationEngine


def controls_from_simulation(engine: SimulationEngine) -> TwinControls:
    """Return the simulation's current controls with the *actual* spool speed."""
    controls = engine.controls
    return replace(controls, n1_target_pct=float(engine.controls.n1_target_pct))


def sync_twin_from_simulation(twin_controller, simulation_engine: SimulationEngine) -> TwinSnapshot | None:
    """Copy controls and degradation state from the simulation into the twin."""
    twin = twin_controller.twin
    twin.clear_faults()
    for fault in simulation_engine.twin.degradation.active_faults():
        twin.set_fault(fault.fault, fault.severity)
    twin_controller.controls = simulation_engine.controls
    return twin_controller.refresh()


def compare_snapshots(a: TwinSnapshot, b: TwinSnapshot) -> dict[str, Any]:
    """Compare two twin snapshots and report maximum absolute differences."""
    pairs = {
        "thrust_kn": (a.result.thrust_kn, b.result.thrust_kn),
        "egt_k": (a.result.egt_k, b.result.egt_k),
        "t4_k": (a.result.t4_k, b.result.t4_k),
        "fuel_flow_kg_s": (a.result.m_fuel_kg_s, b.result.m_fuel_kg_s),
        "health_index": (a.health_index, b.health_index),
    }
    diffs = {key: abs(x - y) for key, (x, y) in pairs.items()}
    return {
        "differences": diffs,
        "max_abs_diff": max(diffs.values()) if diffs else 0.0,
        "consistent": max(diffs.values(), default=0.0) < 1e-6,
    }
