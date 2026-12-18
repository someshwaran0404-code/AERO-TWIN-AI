# VALIDATION REPORT

This report contains **only results that were actually executed** on the project machine. Nothing here is estimated or invented. Commands are reproducible from `C:\AERO_TWIN_AI` with the bundled virtual environment.

## 1. Environment

| Item | Value |
|---|---|
| Platform | Windows (win32) |
| Python | 3.11.9 (`.venv`) |
| Qt | PySide6 6.12.1, pyqtgraph 0.14.0 |
| Core libraries | numpy 2.4.6, pandas 3.1.2, scipy 1.17.1, scikit-learn 1.9.1, xgboost 3.2.0, matplotlib 3.11.2, reportlab 5.1.3, openpyxl 3.1.5, joblib 1.6.0, pytest 9.2.0 |

## 2. Automated test suite

```
cd C:\AERO_TWIN_AI
$env:PYTHONPATH="C:\AERO_TWIN_AI"
.\.venv\Scripts\python.exe -m pytest tests -q
```

**Result: `66 passed in 265.55s (0:04:25)`** (exit code 0).

Coverage of the executed suite:

| File | Area |
|---|---|
| `tests/test_thermodynamics.py` | Atmosphere, isentropic relations, compressor/turbine, combustion, total conditions, nozzle |
| `tests/test_engine.py` | Design-point cycle, station table, T4 fuel solver, limits, degradation model, health index |
| `tests/test_data_loader.py` | Real NASA FD001 loading, RUL file, dataset validation, custom upload mapping, processed round-trip |
| `tests/test_ml.py` | NASA score asymmetry, regression metrics, feature engineering, registry, fleet/engine inference, RUL guard for custom data |
| `tests/test_simulation.py` | Real-time engine stepping, pause/resume/stop, reset, controls, faults, log frame, scenarios, presets |
| `tests/test_digital_twin.py` | Twin snapshot, virtual sensors, baseline comparison, health indicator, fault diagnosis |
| `tests/test_reports.py` | Report sections, provenance legend, PDF/CSV/Excel export |
| `tests/test_gui_smoke.py` | Headless Qt: all 10 pages, navigation signals, twin controls, simulation state machine, upload wizard, RUL availability, diagnosis |

## 3. NASA C-MAPSS data validation

| Check | Executed result |
|---|---|
| FD001 train/test archive read and validated | PASS, no warnings |
| FD004 train/test archive read and validated | PASS, no warnings |
| FD001 official test split in pytest | Validation report passed (errors = 0) |
| Official test RUL file (FD001) | 100 values, all > 0 |
| Training file shape (FD001) | 20 631 rows × 26 columns, 100 engines |

Raw files are read-only and remain in the published NASA units.

## 4. AI model training and evaluation

```
.\.venv\Scripts\python.exe -m ml.train
```

Four subsets trained (Random Forest and XGBoost each), total **517.2 s** (FD001 49.0 s, FD002 172.3 s, FD003 58.5 s, FD004 237.4 s). The selected model per subset is the one with the lowest **engine-level held-out validation RMSE**; it was refitted on all training engines. Test metrics use the last recorded cycle per engine and the official NASA RUL.

### 4.1 RUL regression (actual runs, from `data/models/training_metrics.json`)

| Subset | Model | Val RMSE | Test RMSE | Test MAE | Test R² | NASA score | Bias |
|---|---|---|---|---|---|---|---|
| FD001 | Random Forest ★ | 17.66 | 18.41 | 13.48 | 0.804 | 939.5 | +2.75 |
| FD001 | XGBoost | 18.00 | 18.61 | 13.41 | 0.799 | 799.1 | +2.48 |
| FD002 | Random Forest | 19.22 | 29.65 | 20.74 | 0.696 | 13 285.1 | −6.41 |
| FD002 | XGBoost ★ | 18.99 | 29.18 | 20.42 | 0.706 | 12 188.2 | −6.86 |
| FD003 | Random Forest ★ | 14.96 | 20.11 | 15.20 | 0.764 | 1 440.6 | +4.89 |
| FD003 | XGBoost | 14.97 | 21.02 | 15.86 | 0.742 | 1 861.3 | +4.37 |
| FD004 | Random Forest | 19.32 | 30.81 | 23.16 | 0.681 | 9 057.6 | −6.06 |
| FD004 | XGBoost ★ | 19.26 | 30.98 | 23.30 | 0.677 | 9 280.1 | −6.54 |

★ = selected model. The validation split is 20 % of engines, seed 42; no engine appears in both train and validation.

### 4.2 Anomaly detector and health classifier (official test set)

| Subset | Early-life FP rate | Late detection rate (RUL ≤ 30) | Engines flagged in last 30 cycles | Health accuracy | Health macro-F1 |
|---|---|---|---|---|---|
| FD001 | 0.018 | 0.985 | 0.50 | 0.880 | 0.844 |
| FD002 | 0.018 | 0.517 | 0.552 | 0.880 | 0.832 |
| FD003 | 0.021 | 0.931 | 0.39 | 0.840 | 0.820 |
| FD004 | 0.020 | 0.412 | 0.46 | 0.835 | 0.760 |

The anomaly detector is an Isolation Forest fitted on healthy training rows (RUL ≥ 100); score 1.0 = 98th percentile of healthy rows. The health classifier is rule-based (RUL thresholds 60/20, anomaly thresholds 1.20/1.60).

## 5. Application integration (real Qt event loop, Windows platform)

Executed with the actual `MainWindow` and `AppState`:

- All **10 pages** created and navigated without error: Mission Overview, Dataset Manager, Engine Digital Twin, Engine Simulation, Performance Analysis, AI Predictive Maintenance, Sensor Monitoring, Fault Diagnosis, Engineering Reports, Settings.
- NASA FD001 test loaded through the UI state (100 engines, 13 096 rows).
- AI page: fleet predictions produced **100 rows × 11 columns**; per-engine trajectory plotted.
- Twin: injected 60 % compressor efficiency fault → **CRITICAL, health index 61.21 %**; diagnosis returned *"Best signature match: Compressor efficiency degradation (shape similarity 100 %, estimated severity 60 %)"*.
- Performance sweep: **15 operating points** computed.
- Simulation controller exercised end-to-end: `running → paused → running → stopped → reset`; log rows 32 → 40, then 0 after reset.
- Custom upload wizard: `sample_custom_turbofan.csv` → validated dataset with **540 rows, 3 engines**, RUL correctly reported NOT AVAILABLE.
- Twelve full-window screenshots rendered successfully at 1370 × 749.

## 6. Engineering report export

Headless report smoke (7 sections, 21 tables, 2 figures, 17.5 s):

| File | Size |
|---|---|
| `output/test_report/smoke.pdf` | 201 653 bytes |
| `output/test_report/smoke.csv` | 289 696 bytes |
| `output/test_report/smoke.xlsx` | 34 256 bytes |

Report exported through the dashboard page (`ReportsPage.export_report("all")`):

| File | Size |
|---|---|
| `output/gui_report_test/aero_twin_report_20261217_210506.pdf` | 122 756 bytes |
| `output/gui_report_test/aero_twin_report_20261217_210506.csv` | 282 661 bytes |
| `output/gui_report_test/aero_twin_report_20261217_210506.xlsx` | 33 708 bytes |

Every report table carries a provenance label (MEASURED / CALCULATED / AI-PREDICTED / SIMULATED / NOT AVAILABLE).

## 7. Known limitations

- Exact timings and metrics depend on the machine; they are reproduced here as executed on the project machine.
- FD002/FD004 (multiple operating conditions) have substantially higher RUL error (RMSE 29–31 cycles) than FD001/FD003.
- The anomaly detector detects late for a large share of FD004 engines (late-detection rate 0.412).
- `REF-TF-01` is a generic teaching-grade engine and the NASA-trained models are research benchmarks; this software is not approved for real maintenance, design or airworthiness decisions.
