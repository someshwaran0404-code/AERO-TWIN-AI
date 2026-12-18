"""NASA C-MAPSS loading, custom upload mapping and processed dataset round-trip."""
from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import SAMPLE_DATA_DIR, nasa_dataset_available
from data_engine.custom_loader import load_custom_file
from data_engine.dataset_loader import list_processed_datasets, load_processed
from data_engine.nasa_loader import NasaDataError, read_nasa_txt, read_rul_file
from data_engine.sensor_mapper import MappingSpec, ParameterMapping, SensorMapper

SAMPLE_CSV = SAMPLE_DATA_DIR / "sample_custom_turbofan.csv"


def test_read_nasa_txt_real_file():
    if not nasa_dataset_available("FD001"):
        pytest.skip("NASA C-MAPSS data is not available")
    from config.settings import NASA_SUBSETS

    frame = read_nasa_txt(NASA_SUBSETS["FD001"].train_path)
    assert frame.shape[1] == 26
    assert frame.shape[0] > 20000
    assert frame["engine_id"].nunique() == 100
    assert not frame.isna().any().any()


def test_read_nasa_txt_missing_file_raises(tmp_path):
    with pytest.raises(NasaDataError):
        read_nasa_txt(tmp_path / "does_not_exist.txt")


def test_read_test_rul_file():
    if not nasa_dataset_available("FD001"):
        pytest.skip("NASA C-MAPSS data is not available")
    from config.settings import NASA_SUBSETS

    rul = read_rul_file(NASA_SUBSETS["FD001"].rul_path)
    assert len(rul) == 100
    assert (rul > 0).all()


def test_load_nasa_dataset_test_split(fd001_test):
    ds = fd001_test
    assert ds.is_nasa and ds.subset_id == "FD001"
    assert ds.kind.value.startswith("NASA")
    assert ds.n_engines == 100
    assert ds.n_rows > 10000
    assert ds.has_rul_ground_truth
    assert ds.channels
    assert ds.validation is not None and ds.validation.passed
    assert ds.meta.get("split") == "test"


def test_sensor_mapper_suggests_nasa_columns():
    mapper = SensorMapper()
    suggestion = mapper.suggest(["unit", "cycle", "setting_1", "setting_2", "s2", "s3", "s4", "s11"])
    assert suggestion.structural.get("engine_id") == "unit"
    assert suggestion.structural.get("cycle") == "cycle"


def test_custom_loader_reads_sample():
    raw = load_custom_file(SAMPLE_CSV)
    assert raw.frame.shape == (540, 12)
    assert {"Engine", "Cycle"} <= set(raw.columns)
    profile = raw.column_profile()
    assert any(p["kind"] == "numeric" for p in profile)


def test_sensor_mapper_suggests_sample_columns():
    raw = load_custom_file(SAMPLE_CSV)
    mapper = SensorMapper()
    suggestion = mapper.suggest(raw.columns)
    assert suggestion.structural.get("engine_id") == "Engine"
    assert suggestion.structural.get("cycle") == "Cycle"
    mapped = {k: v.column for k, v in suggestion.parameters.items() if v.column}
    assert len(mapped) == 10
    assert "rpm" not in mapped


def test_build_custom_dataset_from_suggestions():
    from data_engine.dataset_loader import build_custom_dataset

    raw = load_custom_file(SAMPLE_CSV)
    mapper = SensorMapper()
    suggestion = mapper.suggest(raw.columns)
    spec = MappingSpec(
        structural={k: v for k, v in suggestion.structural.items() if v},
        parameters={
            k: ParameterMapping(column=v.column, unit=v.unit)
            for k, v in suggestion.parameters.items()
            if v.column
        },
    )
    assert mapper.validate_mapping(spec, raw.columns) == []
    ds = build_custom_dataset(raw, spec, name="pytest_custom", mapper=mapper)
    assert ds.n_rows == 540
    assert ds.n_engines == 3
    assert ds.kind.value == "Custom upload"
    assert ds.subset_id is None
    availability = {r["parameter"]: r["status"] for r in ds.parameter_availability_rows()}
    assert any(status == "NOT AVAILABLE" for status in availability.values())
    assert ds.validation is not None


def test_processed_dataset_round_trip():
    assert "sample_custom_turbofan" in list_processed_datasets()
    ds = load_processed("sample_custom_turbofan")
    assert ds.name == "sample_custom_turbofan"
    assert ds.n_rows == 540
    assert ds.n_engines == 3
    assert ds.source_path


def test_mapper_validation_flags_unknown_column():
    mapper = SensorMapper()
    spec = MappingSpec(parameters={"egt": ParameterMapping(column="nope", unit="K")})
    problems = mapper.validate_mapping(spec, ["egt"])
    assert problems
