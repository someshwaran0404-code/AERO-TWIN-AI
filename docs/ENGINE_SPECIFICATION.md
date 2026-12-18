# ENGINE SPECIFICATION — REF-TF-01

## Identity and disclaimer

| Field | Value |
|---|---|
| Engine ID | `REF-TF-01` |
| Name | Generic Two-Spool High-Bypass Reference Turbofan |
| Type | Two-spool, separate-exhaust, high-bypass turbofan |
| Purpose | Teaching-grade reference engine for simulation and software validation |

> **Disclaimer.** `REF-TF-01` is a generic, teaching-grade reference engine defined for simulation and software validation. It is **NOT** a model of any specific commercial or military engine and must not be used for design, certification, flight planning or airworthiness decisions.

The engine definition lives in `config/engine_config.json`; it is loaded by `config.settings.load_engine_config()` and solved by `core.engine_model.EngineModel`.

## Cycle architecture

```
 Freestream/ram ──► Fan ──┬──► bypass duct ──► bypass nozzle
                         └──► HPC ──► Combustor ──► HPT ──► LPT ──► core nozzle
                                ▲                 │         │
                                └──── HP spool ◄──┘         │
                                      LP spool ◄────────────┘
```

- The **fan** is driven by the **LP spool** (low-pressure turbine, LPT).
- The **high-pressure compressor (HPC)** is driven by the **high-pressure turbine (HPT)**.
- The combustor is an annular burner with a pressure loss and combustion efficiency.
- Core and bypass streams expand through separate converging nozzles.

## Gas-path stations

| Station | Meaning |
|---|---|
| 0 | Freestream / ram conditions |
| 2 | Fan inlet (engine inlet) |
| 13 | Fan bypass outlet (bypass duct) |
| 25 | HPC inlet (core stream) |
| 3 | HPC outlet / combustor inlet |
| 4 | Combustor outlet / turbine inlet (T4) |
| 45 | HPT outlet |
| 5 | LPT outlet — reported as **EGT** |

## Design point

Sea-level static, ISA, corrected fan speed 100 %.

| Parameter | Value |
|---|---|
| Ambient temperature | 288.15 K |
| Ambient pressure | 101 325 Pa |
| Mach | 0.0 |
| Fan pressure ratio | 1.60 |
| Fan isentropic efficiency | 0.89 |
| HPC pressure ratio | 12.0 |
| HPC isentropic efficiency | 0.87 |
| Combustor pressure loss fraction | 0.05 |
| Combustor efficiency | 0.995 |
| Turbine inlet temperature (T4) | 1750 K |
| HPT isentropic efficiency | 0.89 |
| LPT isentropic efficiency | 0.90 |
| Bypass ratio | 5.0 |
| Total mass flow | 180 kg/s |
| Inlet pressure recovery | 0.99 |
| Nozzle total pressure loss fraction | 0.01 |
| Nozzle velocity coefficient | 0.97 |
| Bypass duct pressure loss fraction | 0.01 |
| HP / LP spool mechanical efficiency | 0.99 / 0.99 |
| Fuel lower heating value | 43.0 MJ/kg |
| Design fan / core speed | 3900 rpm / 14 500 rpm |

## Operating limits

Enforced by `EngineModel.validate_operating_point()` and `EngineLimitError`.

| Limit | Value |
|---|---|
| N1 corrected speed | 25 – 105 % |
| Turbine inlet temperature | 700 – 1850 K |
| Ambient temperature | 200 – 330 K |
| Ambient pressure | 16 000 – 110 000 Pa |
| Altitude | −500 – 12 500 m |
| Mach | 0.0 – 0.9 |
| Fuel flow | 0.05 – 2.0 kg/s |
| Compressor efficiency multiplier | 0.70 – 1.00 |
| Turbine efficiency multiplier | 0.70 – 1.00 |
| Exhaust gas temperature (EGT) | ≤ 1320 K |
| Minimum T4 − T3 | 60 K |
| Minimum exit − inlet temperature | 5 K |

## Degradation reference (full severity)

| Effect | Magnitude |
|---|---|
| Compressor efficiency loss | 9 % |
| Turbine efficiency loss | 7 % |
| Fuel consumption increase | 6 % |
| Combustor pressure-loss increase | 5 % |
| HPC flow-capacity loss | 5 % |
| EGT rise | 60 K |
| Vibration increase | 7 mm/s |

Fault severities (0–1) scale these reference effects. The nine library entries are `healthy`, `compressor_efficiency`, `fan_efficiency`, `turbine_efficiency`, `fuel_consumption`, `pressure_loss`, `temperature_anomaly`, `sensor_drift` and `sensor_noise` (`core/degradation_model.py`).

## Numerical settings

| Setting | Value |
|---|---|
| T4 solver tolerance | 0.05 K |
| T4 solver max iterations | 80 |
| Fuel solver tolerance | 1e-6 kg/s |
| Fuel solver max iterations | 80 |

## Modelling assumptions

- Ideal gas with constant specific heats per section: cold section γ = 1.40 (cp ≈ 1004.7 J/kg·K), hot section γ = 1.33 (cp ≈ 1156.9 J/kg·K).
- Steady-state component maps are analytic (no empirical compressor/turbine maps are supplied with the project); the fan/HPC pressure ratio follows a corrected-speed power law.
- One-dimensional flow, uniform total quantities at each station, no cooling/bleed mass accounting in the reference engine.
- The degradation model applies multiplicative efficiency/flow faults and additive EGT/vibration effects; it is a SIMULATION, not a physics-of-failure model.

## Provenance

Every computed value from this engine is **CALCULATED** (thermodynamic model) or **SIMULATED** (twin/simulation). Virtual sensor readings are SIMULATED; the engine never produces MEASURED values.
