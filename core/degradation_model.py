"""Engine degradation and fault-injection model.

Every fault in this module is *simulated*.  Fault severities are dimensionless
values in [0, 1] where 1 corresponds to the reference degradation magnitude
declared in config/engine_config.json (``degradation_reference``).

Thermodynamic faults change the cycle (efficiency, pressure loss, flow
capacity).  Measurement faults (EGT sensor drift, sensor noise) only change
what the virtual sensors report and never change the calculated cycle.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

FAULT_LIBRARY: dict[str, dict[str, str]] = {
    "healthy": {
        "label": "Healthy engine",
        "kind": "none",
        "description": "No fault. All component health multipliers are 1.0.",
    },
    "compressor_efficiency": {
        "label": "Compressor efficiency degradation",
        "kind": "thermodynamic",
        "description": "HPC isentropic efficiency falls and core flow capacity is reduced.",
    },
    "fan_efficiency": {
        "label": "Fan efficiency degradation",
        "kind": "thermodynamic",
        "description": "Fan isentropic efficiency falls (reduced LP spool capability).",
    },
    "turbine_efficiency": {
        "label": "Turbine efficiency degradation",
        "kind": "thermodynamic",
        "description": "HPT and LPT isentropic efficiencies fall.",
    },
    "fuel_consumption": {
        "label": "Increased fuel consumption",
        "kind": "thermodynamic",
        "description": "Combustor efficiency falls, so more fuel is needed for the same T4.",
    },
    "pressure_loss": {
        "label": "Combustor pressure loss",
        "kind": "thermodynamic",
        "description": "Combustor total-pressure loss increases above its design value.",
    },
    "temperature_anomaly": {
        "label": "Temperature anomaly (EGT bias)",
        "kind": "measurement+thermodynamic",
        "description": "Adds a positive EGT indication bias (hot-section temperature anomaly).",
    },
    "sensor_drift": {
        "label": "Sensor drift (EGT)",
        "kind": "measurement",
        "description": "EGT indication drifts upward progressively during the simulation.",
    },
    "sensor_noise": {
        "label": "Sensor noise",
        "kind": "measurement",
        "description": "Increases broadband noise on the virtual sensor measurements.",
    },
}

FAULT_ORDER: tuple[str, ...] = tuple(FAULT_LIBRARY.keys())

THERMODYNAMIC_FAULTS = tuple(
    key for key, meta in FAULT_LIBRARY.items() if meta["kind"].startswith("thermodynamic")
)


@dataclass(frozen=True)
class HealthParameters:
    """Instantaneous component health multipliers passed to the engine model."""

    eta_fan_mult: float = 1.0
    eta_hpc_mult: float = 1.0
    eta_hpt_mult: float = 1.0
    eta_lpt_mult: float = 1.0
    combustor_eff_mult: float = 1.0
    burner_dp_add: float = 0.0
    core_flow_mult: float = 1.0
    egt_bias_k: float = 0.0
    vibration_add_mm_s: float = 0.0
    noise_level: float = 0.0

    def with_manual_efficiencies(
        self, compressor_efficiency_mult: float = 1.0, turbine_efficiency_mult: float = 1.0
    ) -> "HealthParameters":
        """Apply the user-facing compressor/turbine efficiency controls."""
        return replace(
            self,
            eta_hpc_mult=self.eta_hpc_mult * compressor_efficiency_mult,
            eta_hpt_mult=self.eta_hpt_mult * turbine_efficiency_mult,
            eta_lpt_mult=self.eta_lpt_mult * turbine_efficiency_mult,
        )

    @property
    def efficiency_retention(self) -> float:
        """Mean retention of the turbomachinery and combustor efficiencies (0..1)."""
        return (
            self.eta_fan_mult
            + self.eta_hpc_mult
            + self.eta_hpt_mult
            + self.eta_lpt_mult
            + self.combustor_eff_mult
        ) / 5.0

    def describe_active(self) -> list[str]:
        """Human-readable list of health parameters that differ from healthy."""
        items: list[str] = []
        if self.eta_fan_mult < 1.0:
            items.append(f"fan efficiency x{self.eta_fan_mult:.4f}")
        if self.eta_hpc_mult < 1.0:
            items.append(f"HPC efficiency x{self.eta_hpc_mult:.4f}")
        if self.eta_hpt_mult < 1.0:
            items.append(f"HPT efficiency x{self.eta_hpt_mult:.4f}")
        if self.eta_lpt_mult < 1.0:
            items.append(f"LPT efficiency x{self.eta_lpt_mult:.4f}")
        if self.combustor_eff_mult < 1.0:
            items.append(f"combustor efficiency x{self.combustor_eff_mult:.4f}")
        if self.burner_dp_add > 1e-9:
            items.append(f"combustor pressure loss +{self.burner_dp_add * 100:.2f} pt")
        if self.core_flow_mult < 1.0:
            items.append(f"core flow capacity x{self.core_flow_mult:.4f}")
        if abs(self.egt_bias_k) > 1e-9:
            items.append(f"EGT indication bias +{self.egt_bias_k:.1f} K")
        return items


@dataclass
class FaultState:
    """One active injected fault with its severity."""

    fault: str
    severity: float = 0.0

    def __post_init__(self) -> None:
        if self.fault not in FAULT_LIBRARY:
            raise KeyError(f"unknown fault type: {self.fault}")
        if not 0.0 <= self.severity <= 1.0:
            raise ValueError("fault severity must be within [0, 1]")

    @property
    def label(self) -> str:
        return FAULT_LIBRARY[self.fault]["label"]


class DegradationModel:
    """Aggregates injected faults into instantaneous health parameters.

    ``sensor_drift`` accumulates with simulation time and reaches its full
    configured bias after ``drift_time_constant_s`` seconds at severity 1.
    """

    DRIFT_TIME_CONSTANT_S = 120.0

    def __init__(self, engine_config: dict):
        reference = engine_config.get("degradation_reference", {})
        self._ref = {
            "eta_compressor_loss": float(reference.get("compressor_efficiency_loss_at_full_severity", 0.09)),
            "eta_turbine_loss": float(reference.get("turbine_efficiency_loss_at_full_severity", 0.07)),
            "fan_loss": float(reference.get("fan_efficiency_loss_at_full_severity", 0.06)),
            "fuel_increase": float(reference.get("fuel_consumption_increase_at_full_severity", 0.06)),
            "dp_increase": float(reference.get("combustor_pressure_loss_increase_at_full_severity", 0.05)),
            "flow_loss": float(reference.get("hpc_flow_capacity_loss_at_full_severity", 0.05)),
            "egt_rise_k": float(reference.get("egt_rise_at_full_severity_K", 60.0)),
            "vibration_mm_s": float(reference.get("vibration_increase_at_full_severity_mm_s", 7.0)),
        }
        self.faults: dict[str, FaultState] = {}
        self.elapsed_s: float = 0.0
        self.drift_accumulated_k: float = 0.0

    # ------------------------------------------------------------------ setup
    def set_fault(self, fault: str, severity: float) -> None:
        if fault == "healthy":
            self.faults.pop("healthy", None)
            return
        if fault not in FAULT_LIBRARY:
            raise KeyError(f"unknown fault type: {fault}")
        severity = float(min(max(severity, 0.0), 1.0))
        if severity <= 0.0:
            self.faults.pop(fault, None)
        else:
            self.faults[fault] = FaultState(fault, severity)

    def set_faults(self, faults: dict[str, float] | list[FaultState]) -> None:
        self.faults.clear()
        self.drift_accumulated_k = 0.0
        items = faults.items() if isinstance(faults, dict) else [(f.fault, f.severity) for f in faults]
        for fault, severity in items:
            self.set_fault(fault, severity)

    def clear(self) -> None:
        self.faults.clear()
        self.elapsed_s = 0.0
        self.drift_accumulated_k = 0.0

    def reset(self) -> None:
        self.clear()

    # ------------------------------------------------------------- simulation
    def step(self, dt_s: float) -> None:
        """Advance time-dependent effects (sensor drift)."""
        if dt_s <= 0:
            return
        self.elapsed_s += dt_s
        drift = self.faults.get("sensor_drift")
        if drift is not None:
            rate = self._ref["egt_rise_k"] * drift.severity
            self.drift_accumulated_k += rate * dt_s / self.DRIFT_TIME_CONSTANT_S

    # --------------------------------------------------------------- querying
    def active_faults(self) -> list[FaultState]:
        return [self.faults[k] for k in FAULT_LIBRARY if k in self.faults]

    def active_labels(self) -> list[str]:
        return [FAULT_LIBRARY[k]["label"] for k in FAULT_LIBRARY if k in self.faults]

    def has_thermodynamic_fault(self) -> bool:
        return any(
            FAULT_LIBRARY[k]["kind"].startswith("thermodynamic") for k in self.faults
        )

    def active_thermal_severity(self) -> float:
        """Largest severity among faults that physically affect the gas path."""
        return max(
            (
                f.severity
                for f in self.faults.values()
                if FAULT_LIBRARY[f.fault]["kind"].startswith("thermodynamic")
            ),
            default=0.0,
        )

    def health_parameters(self) -> HealthParameters:
        eta_fan = eta_hpc = eta_hpt = eta_lpt = combustor = 1.0
        dp_add = 0.0
        flow_mult = 1.0
        egt_bias = 0.0
        noise = 0.0
        thermal_max = 0.0

        for fault, state in self.faults.items():
            s = state.severity
            if fault == "compressor_efficiency":
                eta_hpc *= 1.0 - self._ref["eta_compressor_loss"] * s
                flow_mult *= 1.0 - self._ref["flow_loss"] * s
            elif fault == "fan_efficiency":
                eta_fan *= 1.0 - self._ref["fan_loss"] * s
            elif fault == "turbine_efficiency":
                eta_hpt *= 1.0 - self._ref["eta_turbine_loss"] * s
                eta_lpt *= 1.0 - self._ref["eta_turbine_loss"] * s
            elif fault == "fuel_consumption":
                combustor *= 1.0 / (1.0 + self._ref["fuel_increase"] * s)
            elif fault == "pressure_loss":
                dp_add += self._ref["dp_increase"] * s
            elif fault == "temperature_anomaly":
                egt_bias += self._ref["egt_rise_k"] * s
            elif fault == "sensor_drift":
                egt_bias += self.drift_accumulated_k
            elif fault == "sensor_noise":
                noise = max(noise, 0.012 * s)
            if FAULT_LIBRARY[fault]["kind"].startswith("thermodynamic"):
                thermal_max = max(thermal_max, s)

        return HealthParameters(
            eta_fan_mult=eta_fan,
            eta_hpc_mult=eta_hpc,
            eta_hpt_mult=eta_hpt,
            eta_lpt_mult=eta_lpt,
            combustor_eff_mult=combustor,
            burner_dp_add=dp_add,
            core_flow_mult=flow_mult,
            egt_bias_k=egt_bias,
            vibration_add_mm_s=self._ref["vibration_mm_s"] * thermal_max,
            noise_level=noise,
        )

    def snapshot(self) -> dict:
        """Serialisable state for logging, reporting and the GUI."""
        return {
            "elapsed_s": self.elapsed_s,
            "faults": [
                {
                    "fault": f.fault,
                    "label": f.label,
                    "kind": FAULT_LIBRARY[f.fault]["kind"],
                    "severity": f.severity,
                }
                for f in self.active_faults()
            ],
            "drift_accumulated_k": self.drift_accumulated_k,
            "health": self.health_parameters().__dict__,
        }

    def project_cycles_to_threshold(
        self, severity: float, cycles_to_threshold: float = 0.85, severity_rate: float = 0.01
    ) -> float | None:
        """Projected cycles until severity reaches a threshold (SIMULATED).

        Uses the user-facing degradation rate (severity per cycle) from the
        scenario settings.  Returns ``None`` when no degradation is active or
        the threshold has already been reached.
        """
        if not math.isfinite(severity) or severity <= 0.0 or severity_rate <= 0.0:
            return None
        if severity >= cycles_to_threshold:
            return 0.0
        return max(0.0, (cycles_to_threshold - severity) / severity_rate)
