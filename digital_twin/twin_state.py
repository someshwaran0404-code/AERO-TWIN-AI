"""Immutable state objects exchanged between the twin, simulation and GUI."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.engine_model import EngineResult
from core.performance_calculator import PerformanceMetrics


@dataclass(frozen=True)
class TwinControls:
    """Simulation control inputs (all SIMULATED)."""

    n1_target_pct: float = 88.0
    altitude_m: float = 0.0
    mach: float = 0.0
    isa_deviation_k: float = 0.0
    ambient_temperature_k: float | None = None   # None -> ISA at altitude (+ deviation)
    ambient_pressure_pa: float | None = None     # None -> ISA at altitude
    auto_fuel: bool = True                       # True: fuel flow scheduled to hold T4 target
    t4_target_k: float = 1680.0                  # used when auto_fuel is True
    fuel_flow_kg_s: float = 0.55                 # used when auto_fuel is False
    compressor_efficiency_mult: float = 1.0      # manual health control (0.70 .. 1.0)
    turbine_efficiency_mult: float = 1.0         # manual health control (0.70 .. 1.0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "n1_target_pct": self.n1_target_pct,
            "altitude_m": self.altitude_m,
            "mach": self.mach,
            "isa_deviation_k": self.isa_deviation_k,
            "ambient_temperature_k": self.ambient_temperature_k,
            "ambient_pressure_pa": self.ambient_pressure_pa,
            "auto_fuel": self.auto_fuel,
            "t4_target_k": self.t4_target_k,
            "fuel_flow_kg_s": self.fuel_flow_kg_s,
            "compressor_efficiency_mult": self.compressor_efficiency_mult,
            "turbine_efficiency_mult": self.turbine_efficiency_mult,
        }


@dataclass(frozen=True)
class SensorReading:
    """One virtual sensor value.  Always SIMULATED - never a real measurement."""

    key: str
    label: str
    unit: str
    value: float
    group: str = "gas path"
    provenance: str = "SIMULATED"
    note: str = ""


@dataclass(frozen=True)
class TwinSnapshot:
    """Complete instantaneous state of the digital twin."""

    time_s: float
    cycle: int
    controls: TwinControls
    n1_pct_actual: float
    n1_pct_target: float
    result: EngineResult
    metrics: PerformanceMetrics
    baseline: EngineResult | None
    baseline_metrics: PerformanceMetrics | None
    sensor_readings: dict[str, SensorReading] = field(default_factory=dict)
    component_health: dict[str, float] = field(default_factory=dict)
    fault_labels: tuple[str, ...] = ()
    faults: tuple[dict[str, Any], ...] = ()
    flags: tuple[str, ...] = ()
    provenance: str = "SIMULATED"

    # ------------------------------------------------------- convenience proxies
    @property
    def health_status(self) -> str:
        return self.metrics.health_status

    @property
    def health_index(self) -> float:
        return self.metrics.health_index

    @property
    def operating_mode(self) -> str:
        return self.metrics.operating_mode

    @property
    def thrust_kn(self) -> float:
        return self.result.thrust_kn

    @property
    def egt_k(self) -> float:
        return self.result.egt_k

    @property
    def t4_k(self) -> float:
        return self.result.t4_k

    @property
    def fuel_flow_kg_s(self) -> float:
        return self.result.m_fuel_kg_s

    @property
    def has_active_fault(self) -> bool:
        return bool(self.fault_labels)

    @property
    def thrust_delta_pct(self) -> float | None:
        if self.baseline is None or self.baseline.thrust_total_n <= 0:
            return None
        return (self.result.thrust_total_n / self.baseline.thrust_total_n - 1.0) * 100.0

    @property
    def egt_delta_k(self) -> float | None:
        if self.baseline is None:
            return None
        return self.result.egt_k - self.baseline.egt_k

    @property
    def tsfc_delta_pct(self) -> float | None:
        if self.baseline is None or not (self.baseline.tsfc_g_per_kn_s > 0):
            return None
        return (self.result.tsfc_g_per_kn_s / self.baseline.tsfc_g_per_kn_s - 1.0) * 100.0

    @property
    def flags_text(self) -> str:
        if not self.flags:
            return "none"
        return "; ".join(self.flags)

    def reading(self, key: str) -> float | None:
        item = self.sensor_readings.get(key)
        return item.value if item is not None else None

    # ------------------------------------------------------------- tabular views
    def summary_rows(self) -> list[dict[str, Any]]:
        """Key values with explicit provenance tags for the UI and reports."""
        r = self.result
        rows: list[dict[str, Any]] = [
            {"parameter": "N1 (corrected fan speed)", "value": round(self.n1_pct_actual, 2), "unit": "%", "provenance": "SIMULATED (control)"},
            {"parameter": "N2 (corrected core speed)", "value": round(r.n2_pct, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Fan speed", "value": round(r.n1_rpm, 1), "unit": "rpm", "provenance": "CALCULATED"},
            {"parameter": "Core speed", "value": round(r.n2_rpm, 1), "unit": "rpm", "provenance": "CALCULATED"},
            {"parameter": "Net thrust", "value": round(r.thrust_kn, 3), "unit": "kN", "provenance": "CALCULATED"},
            {"parameter": "Fuel flow", "value": round(r.m_fuel_kg_s, 4), "unit": "kg/s", "provenance": "CALCULATED"},
            {"parameter": "TSFC", "value": round(r.tsfc_g_per_kn_s, 3), "unit": "g/(kN s)", "provenance": "CALCULATED"},
            {"parameter": "EGT (T50)", "value": round(r.egt_k, 2), "unit": "K", "provenance": "CALCULATED"},
            {"parameter": "EGT margin", "value": round(r.egt_margin_k, 2), "unit": "K", "provenance": "CALCULATED"},
            {"parameter": "Turbine inlet temperature T4", "value": round(r.t4_k, 2), "unit": "K", "provenance": "CALCULATED"},
            {"parameter": "Compressor outlet temperature T3", "value": round(r.t3_k, 2), "unit": "K", "provenance": "CALCULATED"},
            {"parameter": "Overall pressure ratio", "value": round(r.overall_pressure_ratio, 3), "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Thermal efficiency", "value": round(r.eta_thermal * 100.0, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Propulsive efficiency", "value": None if r.eta_propulsive is None else round(r.eta_propulsive * 100.0, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Overall efficiency", "value": None if r.eta_overall is None else round(r.eta_overall * 100.0, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Operating mode", "value": self.operating_mode, "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Health index", "value": round(self.health_index, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Health status", "value": self.health_status, "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Active faults", "value": "; ".join(self.fault_labels) if self.fault_labels else "none", "unit": "-", "provenance": "SIMULATED"},
            {"parameter": "Limit flags", "value": self.flags_text, "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Simulated time", "value": round(self.time_s, 2), "unit": "s", "provenance": "SIMULATED"},
        ]
        return rows

    def comparison_rows(self) -> list[dict[str, Any]]:
        """Baseline (healthy) vs current (possibly degraded) at the same controls."""
        if self.baseline is None:
            return []
        b, d = self.baseline, self.result
        pairs = [
            ("Net thrust", b.thrust_kn, d.thrust_kn, "kN"),
            ("Fuel flow", b.m_fuel_kg_s, d.m_fuel_kg_s, "kg/s"),
            ("TSFC", b.tsfc_g_per_kn_s, d.tsfc_g_per_kn_s, "g/(kN s)"),
            ("EGT (T50)", b.egt_k, d.egt_k, "K"),
            ("Turbine inlet temperature T4", b.t4_k, d.t4_k, "K"),
            ("HPC outlet temperature T3", b.t3_k, d.t3_k, "K"),
            ("HPT outlet temperature T45", b.t45_k, d.t45_k, "K"),
            ("Core mass flow", b.m_core_kg_s, d.m_core_kg_s, "kg/s"),
            ("Overall pressure ratio", b.overall_pressure_ratio, d.overall_pressure_ratio, "-"),
            ("HPC pressure ratio", b.hpc_pressure_ratio, d.hpc_pressure_ratio, "-"),
            ("Thermal efficiency (%)", b.eta_thermal * 100.0, d.eta_thermal * 100.0, "%"),
            ("EGT margin", b.egt_margin_k, d.egt_margin_k, "K"),
        ]
        rows: list[dict[str, Any]] = []
        for label, base, cur, unit in pairs:
            delta = cur - base
            pct = (delta / base * 100.0) if base not in (0, None) else None
            rows.append(
                {
                    "parameter": label, "unit": unit, "baseline": base, "current": cur,
                    "delta": delta, "delta_pct": pct,
                    "provenance": "SIMULATED (cycle calculation)",
                }
            )
        return rows
