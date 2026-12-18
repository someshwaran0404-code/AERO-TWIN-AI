"""Derived performance metrics and transparent health scoring."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from core.degradation_model import HealthParameters
from core.engine_model import EngineModel, EngineResult
from core.thermodynamics import ThermodynamicError


@dataclass(frozen=True)
class PerformanceMetrics:
    operating_mode: str
    health_index: float                 # 0..100
    health_status: str                  # NORMAL / WARNING / CRITICAL
    efficiency_retention: float         # 0..1 mean turbomachinery efficiency retention
    egt_margin_k: float
    egt_margin_fraction: float          # margin / design margin
    thrust_n: float
    thrust_kn: float
    tsfc_g_per_kn_s: float
    fuel_flow_kg_s: float
    eta_thermal: float
    eta_propulsive: float | None
    eta_overall: float | None
    specific_thrust_n_s_per_kg: float
    overall_pressure_ratio: float
    flags: tuple[str, ...]

    def as_rows(self) -> list[dict[str, Any]]:
        def pct(value: float | None) -> float | None:
            return None if value is None else 100.0 * value

        return [
            {"parameter": "Operating mode", "value": self.operating_mode, "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Health index", "value": round(self.health_index, 2), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Health status", "value": self.health_status, "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "Net thrust", "value": round(self.thrust_kn, 3), "unit": "kN", "provenance": "CALCULATED"},
            {"parameter": "Thrust specific fuel consumption", "value": round(self.tsfc_g_per_kn_s, 3), "unit": "g/(kN s)", "provenance": "CALCULATED"},
            {"parameter": "Fuel flow", "value": round(self.fuel_flow_kg_s, 4), "unit": "kg/s", "provenance": "CALCULATED"},
            {"parameter": "Thermal efficiency", "value": pct(self.eta_thermal), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Propulsive efficiency", "value": pct(self.eta_propulsive), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Overall efficiency", "value": pct(self.eta_overall), "unit": "%", "provenance": "CALCULATED"},
            {"parameter": "Specific thrust", "value": round(self.specific_thrust_n_s_per_kg, 2), "unit": "N s/kg", "provenance": "CALCULATED"},
            {"parameter": "Overall pressure ratio", "value": round(self.overall_pressure_ratio, 3), "unit": "-", "provenance": "CALCULATED"},
            {"parameter": "EGT margin", "value": round(self.egt_margin_k, 2), "unit": "K", "provenance": "CALCULATED"},
        ]


class PerformanceCalculator:
    """Computes derived metrics from a solved :class:`EngineResult`.

    Health index (documented in docs/MATHEMATICAL_MODEL.md)::

        health_index = 100 * (0.50 * efficiency_retention
                              + 0.25 * egt_term
                              + 0.25 * tsfc_term)

        egt_term  = clamp(1 - max(0, EGT - EGT_healthy) / 60 K, 0, 1)
        tsfc_term = clamp(1 - max(0, TSFC / TSFC_healthy - 1) / 0.02, 0, 1)

    The healthy reference is the all-healthy engine solved at the *same*
    control inputs and ambient conditions, so the index is independent of
    throttle setting.  Both terms are therefore degradation signatures:
    EGT rise and TSFC penalty relative to the healthy engine.

    Status thresholds (twin-level, based on the health index):
        NORMAL   health_index >= 92 and no EGT/T4 limit flag
        WARNING  70 <= health_index < 92 or a T4 limit flag
        CRITICAL health_index < 70 or EGT limit exceeded
    """

    NORMAL_MIN = 92.0
    WARNING_MIN = 70.0
    EFFICIENCY_WEIGHT = 0.50
    EGT_WEIGHT = 0.25
    TSFC_WEIGHT = 0.25
    TSFC_PENALTY_REFERENCE = 0.02

    def __init__(self, engine: EngineModel):
        self.engine = engine
        reference = engine.config.get("degradation_reference", {})
        self.egt_rise_reference_k = max(
            float(reference.get("egt_rise_at_full_severity_K", 60.0)), 1.0
        )
        try:
            design = engine.design_point()
            self.design_egt_margin_k = max(design.egt_margin_k, 5.0)
            self.design_thrust_n = design.thrust_total_n
            self.design_tsfc = design.tsfc_g_per_kn_s
        except ThermodynamicError:
            self.design_egt_margin_k = 50.0
            self.design_thrust_n = float("nan")
            self.design_tsfc = float("nan")

    @staticmethod
    def operating_mode(n1_pct: float) -> str:
        if n1_pct < 45.0:
            return "IDLE"
        if n1_pct < 75.0:
            return "PART POWER / CLIMB"
        if n1_pct < 95.0:
            return "CRUISE"
        return "HIGH POWER / TAKE-OFF"

    def healthy_reference(self, result: EngineResult) -> EngineResult | None:
        """Solve the all-healthy engine at the same control inputs and ambient.

        Used to quantify the *degradation-induced* EGT rise at the same power
        setting, so that the health index does not depend on throttle setting.
        """
        healthy_op = replace(result.operating_point, health=HealthParameters())
        try:
            return self.engine.solve(healthy_op)
        except ThermodynamicError:
            return None

    def healthy_reference_or_raise(self, result: EngineResult) -> EngineResult:
        ref = self.healthy_reference(result)
        if ref is None:
            raise ThermodynamicError("healthy reference could not be solved")
        return ref

    def egt_excess(self, result: EngineResult, reference: EngineResult | None = None) -> float:
        """EGT rise above the healthy engine at the same operating point (K)."""
        ref = reference if reference is not None else self.healthy_reference(result)
        if ref is None:
            return 0.0
        return max(0.0, result.egt_k - ref.egt_k)

    def egt_margin_fraction(self, result: EngineResult) -> float:
        return result.egt_margin_k / self.design_egt_margin_k

    def health_index(self, result: EngineResult, reference: EngineResult | None = None) -> float:
        ref = reference if reference is not None else self.healthy_reference(result)
        retention = result.health.efficiency_retention
        egt_excess = max(0.0, result.egt_k - ref.egt_k) if ref is not None else 0.0
        egt_term = min(max(1.0 - egt_excess / self.egt_rise_reference_k, 0.0), 1.0)
        if ref is not None and ref.tsfc_g_per_kn_s > 0 and result.tsfc_g_per_kn_s > 0:
            tsfc_penalty = max(0.0, result.tsfc_g_per_kn_s / ref.tsfc_g_per_kn_s - 1.0)
            tsfc_term = min(
                max(1.0 - tsfc_penalty / self.TSFC_PENALTY_REFERENCE, 0.0), 1.0
            )
        else:
            tsfc_term = 0.0
        return 100.0 * (
            self.EFFICIENCY_WEIGHT * retention
            + self.EGT_WEIGHT * egt_term
            + self.TSFC_WEIGHT * tsfc_term
        )

    def health_status(self, result: EngineResult) -> str:
        index = self.health_index(result)
        if index < self.WARNING_MIN or "EGT_LIMIT_EXCEEDED" in result.flags:
            return "CRITICAL"
        if index < self.NORMAL_MIN or "T4_LIMIT_MAX" in result.flags:
            return "WARNING"
        return "NORMAL"

    def calculate(self, result: EngineResult) -> PerformanceMetrics:
        index = self.health_index(result)
        return PerformanceMetrics(
            operating_mode=self.operating_mode(result.n1_pct),
            health_index=index,
            health_status=self.health_status(result),
            efficiency_retention=result.health.efficiency_retention,
            egt_margin_k=result.egt_margin_k,
            egt_margin_fraction=self.egt_margin_fraction(result),
            thrust_n=result.thrust_total_n,
            thrust_kn=result.thrust_kn,
            tsfc_g_per_kn_s=result.tsfc_g_per_kn_s,
            fuel_flow_kg_s=result.m_fuel_kg_s,
            eta_thermal=result.eta_thermal,
            eta_propulsive=result.eta_propulsive,
            eta_overall=result.eta_overall,
            specific_thrust_n_s_per_kg=result.specific_thrust_n_s_per_kg,
            overall_pressure_ratio=result.overall_pressure_ratio,
            flags=result.flags,
        )

    def compare_to_baseline(
        self, degraded: EngineResult, baseline: EngineResult
    ) -> list[dict[str, Any]]:
        """Side-by-side baseline vs. degraded comparison (CALCULATED + SIMULATED)."""
        pairs = [
            ("Net thrust", "thrust_kn", "kN"),
            ("Fuel flow", "m_fuel_kg_s", "kg/s"),
            ("TSFC", "tsfc_g_per_kn_s", "g/(kN s)"),
            ("EGT", "egt_k", "K"),
            ("Turbine inlet temperature", "t4_k", "K"),
            ("HPC outlet temperature", "t3_k", "K"),
            ("Core mass flow", "m_core_kg_s", "kg/s"),
            ("Overall pressure ratio", "overall_pressure_ratio", "-"),
            ("Thermal efficiency (%)", "eta_thermal", "%"),
        ]
        rows: list[dict[str, Any]] = []
        for label, attr, unit in pairs:
            base = getattr(baseline, attr)
            deg = getattr(degraded, attr)
            if unit == "%":
                base, deg = base * 100.0, deg * 100.0
            delta = deg - base
            pct = (delta / base * 100.0) if base not in (0, None) else None
            rows.append(
                {
                    "parameter": label,
                    "unit": unit,
                    "baseline": base,
                    "degraded": deg,
                    "delta": delta,
                    "delta_pct": pct,
                    "provenance": "SIMULATED (cycle calculation)",
                }
            )
        return rows
