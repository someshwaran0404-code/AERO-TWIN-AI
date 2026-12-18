# AI METHODOLOGY

## 1. Data

- **Source:** NASA C-MAPSS turbofan degradation datasets FD001–FD004 (`data/raw/CMAPSS`), read unchanged by `data_engine.nasa_loader`.
- **Channels:** structural columns (`engine_id`, `cycle`), 3 operating settings and 21 sensor channels. Constant sensors are removed for modelling, leaving **14 informative sensors**.
- **Subsets:** FD001 (one condition, one fault mode), FD002 (six conditions, one fault mode), FD003 (one condition, two fault modes), FD004 (six conditions, two fault modes). Training files are run-to-failure trajectories; the official test files end before failure and come with the official RUL file.
- **RUL ground truth:** training RUL is derived from each engine's life (`life − cycle`); the official test RUL is read from `RUL_FD00x.txt` and attached to the last recorded cycle of each test engine.

Custom uploads and the digital twin are **never** passed to these models (see §7).

## 2. Features

For each engine, trailing-only features (no future leakage):

| Group | Count | Description |
|---|---|---|
| Raw sensors | 14 | Informative sensor values |
| Rolling mean | 14 | Window = 5 cycles |
| Rolling std | 14 | Window = 5 cycles |
| Delta | 14 | Value minus value 10 cycles earlier |
| Settings | 3 | Operating settings (raw) |
| **Total** | **59** | `ml.feature_engineering.FeatureConfig` |

Features are computed per engine before splitting, so each row only depends on its own engine's past.

## 3. Target

```
y = min(RUL, 125)
```

The conventional C-MAPSS piecewise-linear cap reduces the dominance of healthy long-life rows. Predictions are therefore bounded by the cap and should be read as capped RUL.

## 4. Train / validation protocol

```
                 engines (not rows)
 train (80 %)  ────────────────────────────►  fit
 validation (20 %) ────────────────────────►  model selection
 official test file ───────────────────────►  final test metrics
```

- Split by **engine ID** (`engine_level_split`, seed 42), never by row: no engine appears in both sets.
- Two candidate models are trained per subset: **Random Forest** and **XGBoost** (`ml.rul_model.make_regressor`).
- The model with the **lowest validation RMSE** is selected per subset and **refitted on all training engines**.
- Official test metrics use the last recorded cycle of each test engine and the official NASA RUL.

Selected models: FD001 Random Forest, FD002 XGBoost, FD003 Random Forest, FD004 XGBoost.

## 5. Metrics

```
RMSE = √(mean((ŷ − y)²))
MAE  = mean(|ŷ − y|)
R²   = 1 − Σ(ŷ − y)² / Σ(ȳ − y)²
bias = mean(ŷ − y)

NASA score S = Σ [ exp(−d/13) − 1 ]   if d < 0   (early prediction)
                  exp( d/10) − 1      if d ≥ 0   (late prediction),  d = ŷ − y
```

The asymmetric NASA score penalises late RUL predictions (unsafe) more than early ones.

### Official test results (last cycle per engine, actual training runs)

| Subset | Selected model | RMSE | MAE | R² | NASA score | Bias |
|---|---|---|---|---|---|---|
| FD001 | Random Forest | 18.41 | 13.48 | 0.804 | 939.5 | +2.75 |
| FD002 | XGBoost | 29.18 | 20.42 | 0.706 | 12 188.2 | −6.86 |
| FD003 | Random Forest | 20.11 | 15.20 | 0.764 | 1 440.6 | +4.89 |
| FD004 | XGBoost | 30.98 | 23.30 | 0.677 | 9 280.1 | −6.54 |

The alternative models score: FD001 XGB 18.61 / 799.1, FD002 RF 29.65 / 13 285.1, FD003 XGB 21.02 / 1 861.3, FD004 RF 30.81 / 9 057.6 (RMSE / NASA score). Full metrics are in `data/models/training_metrics.json` and `docs/VALIDATION_REPORT.md`.

## 6. Anomaly detection and health assessment

- **Anomaly detector:** Isolation Forest fitted only on healthy training rows (RUL ≥ 100). The raw score is normalised so that **1.0 = 98th percentile of healthy training rows**. The flag is `score > 1.0`.
- **Evaluation on the official test file:** early-life false-positive rate (fraction of flagged rows while RUL > 30), late-detection rate (engines flagged when RUL ≤ 30), fraction of engines flagged in their last 30 cycles, and mean lead time.
- **Health classifier:** deterministic rules, not a trained model:

| Condition | Status |
|---|---|
| RUL < 20 or anomaly score > 1.60 | CRITICAL |
| RUL < 60 or anomaly score > 1.20 | WARNING |
| otherwise | NORMAL |

| Subset | Early-life FP | Late detection | Flagged in last 30 cycles | Health accuracy | Health macro-F1 |
|---|---|---|---|---|---|
| FD001 | 0.018 | 0.985 | 0.50 | 0.880 | 0.844 |
| FD002 | 0.018 | 0.517 | 0.552 | 0.880 | 0.832 |
| FD003 | 0.021 | 0.931 | 0.39 | 0.840 | 0.820 |
| FD004 | 0.020 | 0.412 | 0.46 | 0.835 | 0.760 |

## 7. Guardrails

- RUL, anomaly and health models run **only** when the active dataset is a NASA C-MAPSS subset whose channels/units match the trained feature configuration.
- The digital twin and custom uploads show **NOT AVAILABLE** for RUL; the twin uses its own physics-based health index instead.
- Missing canonical parameters in uploads are labelled NOT AVAILABLE rather than imputed silently.

## 8. Limitations

- The RUL cap (125 cycles) truncates high-RUL predictions.
- FD002/FD004 (multiple operating conditions) are markedly harder than FD001/FD003; RMSE ≈ 29–31 cycles.
- Anomaly detection is late for FD004 (late-detection rate 0.412); it is a research detector, not a dispatch tool.
- The health classifier is rule-based; its accuracy reflects the chosen thresholds.
- Models are NASA research benchmarks and are **not** approved for real maintenance decisions.
