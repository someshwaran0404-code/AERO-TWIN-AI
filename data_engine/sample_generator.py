"""Generate the bundled SYNTHETIC demo-upload dataset.

The file written to ``data/sample/sample_custom_turbofan.csv`` imitates an
operator's custom export (custom column names and non-SI units) for three
synthetic engines.  It is produced by the REF-TF-01 digital twin and is
explicitly SYNTHETIC - not real aircraft data.  The script then runs the same
custom upload pipeline as the GUI (column suggestion -> mapping -> unit
conversion -> validation -> processed save) so the demo dataset can be loaded
from disk with :func:`data_engine.dataset_loader.synthetic_sample_dataset`.

Usage::

    python -m data_engine.sample_generator
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from config.settings import SAMPLE_DATA_DIR, load_engine_config
from data_engine.custom_loader import load_custom_file
from data_engine.dataset_loader import build_custom_dataset
from data_engine.sensor_mapper import MappingSpec, ParameterMapping, SensorMapper
from digital_twin.twin_engine import TwinEngine
from digital_twin.twin_state import TwinControls

SAMPLE_NAME = "sample_custom_turbofan"
CRUISE_ALT_M = 10667.999999999998  # 35,000 ft
CRUISE_MACH = 0.80
CYCLES_PER_ENGINE = 180
SUBSTEPS = 4  # degradation sub-steps per recorded cycle (dt = 0.25 s)

# (engine label, injected faults) - all faults are SIMULATED.
ENGINE_PROFILES: list[tuple[int, dict[str, float]]] = [
    (101, {}),
    (102, {"compressor_efficiency": 0.30, "sensor_noise": 0.35}),
    (103, {"fuel_consumption": 0.35, "turbine_efficiency": 0.20}),
]


def _run_engine(engine_id: int, faults: dict[str, float], config: dict, seed: int) -> list[dict]:
    twin = TwinEngine(config, seed=seed)
    if faults:
        twin.set_faults(faults)
    controls = TwinControls(
        n1_target_pct=88.0, altitude_m=CRUISE_ALT_M, mach=CRUISE_MACH,
        auto_fuel=True, t4_target_k=1680.0,
    )
    rows: list[dict] = []
    for cycle in range(1, CYCLES_PER_ENGINE + 1):
        for _ in range(SUBSTEPS):
            twin.step_degradation(0.25)
        snap = twin.compute(controls, time_s=float(cycle), cycle=cycle)
        r = snap.sensor_readings
        rows.append(
            {
                "Engine": engine_id,
                "Cycle": cycle,
                # Deliberately operator-style column names and non-SI units.
                "EGT_C": round(r["EGT"].value - 273.15, 1),
                "P3_kPa": round(r["P3"].value, 1),
                "N1_pct": round(r["N1_PCT"].value, 2),
                "FuelFlow_kgh": round(r["FUEL"].value * 3600.0, 1),
                "Thrust_kN": round(r["THRUST"].value, 3),
                "Vib_mms": round(r["VIB"].value, 3),
                "Alt_ft": 35000,
                "Mach": CRUISE_MACH,
                "OilTemp_C": round(r["OIL_T"].value - 273.15, 1),
                "OilPress_bar": round(r["OIL_P"].value / 1.0e5, 3),
            }
        )
    return rows


def generate_raw_frame() -> pd.DataFrame:
    config = load_engine_config()
    rows: list[dict] = []
    for index, (engine_id, faults) in enumerate(ENGINE_PROFILES):
        rows.extend(_run_engine(engine_id, faults, config, seed=1000 + index))
    return pd.DataFrame(rows)


def mapping_from_suggestions(suggestions) -> MappingSpec:
    structural = {key: column for key, column in suggestions.structural.items() if column}
    parameters = {
        key: ParameterMapping(column=suggestion.column, unit=suggestion.unit)
        for key, suggestion in suggestions.parameters.items()
        if suggestion.column is not None and suggestion.unit is not None
    }
    return MappingSpec(structural=structural, parameters=parameters)


def main() -> None:
    SAMPLE_DATA_DIR.mkdir(parents=True, exist_ok=True)
    raw_path = SAMPLE_DATA_DIR / f"{SAMPLE_NAME}.csv"
    frame = generate_raw_frame()
    frame.to_csv(raw_path, index=False)
    print(f"wrote {raw_path} ({len(frame):,} rows, columns: {list(frame.columns)})")

    readme = SAMPLE_DATA_DIR / "README.md"
    readme.write_text(
        "# Synthetic sample upload dataset\n\n"
        f"`{SAMPLE_NAME}.csv` is a **SYNTHETIC** demo file (3 engines x {CYCLES_PER_ENGINE} cycles) produced by the\n"
        "REF-TF-01 digital twin. It is NOT real aircraft data. Column names and units imitate an operator export\n"
        "(degC, kPa, kg/h, kN, mm/s, ft, bar). Use it on the Dataset Manager page to exercise the custom upload\n"
        "workflow (column suggestion -> user mapping -> unit conversion -> validation).\n\n"
        "Engine 101: healthy. Engine 102: compressor efficiency degradation + sensor noise. Engine 103: increased\n"
        "fuel consumption + turbine efficiency degradation. All of these are SIMULATED.\n",
        encoding="utf-8",
    )

    # Exercise the real upload pipeline on the generated file.
    raw = load_custom_file(raw_path)
    mapper = SensorMapper()
    suggestion = mapper.suggest(raw.columns)
    spec = mapping_from_suggestions(suggestion)
    print("suggested structural mapping:", spec.structural)
    print("suggested parameter mapping:", {k: (v.column, v.unit) for k, v in spec.parameters.items()})
    print("unmapped columns:", suggestion.unmapped_columns)
    dataset = build_custom_dataset(raw, spec, name=SAMPLE_NAME, mapper=mapper)
    csv_path = dataset.save_processed()
    print(f"processed dataset saved: {csv_path}")
    print(f"validation: {dataset.validation.status if dataset.validation else 'n/a'}")
    if dataset.validation:
        for issue in dataset.validation.issues:
            print(f"  [{issue.level}] {issue.code}: {issue.message}")


if __name__ == "__main__":
    main()
