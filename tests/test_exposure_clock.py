from copy import deepcopy

import pytest

from pantry_pit.exposure_clock.contracts import StageInputError
from pantry_pit.exposure_clock.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "exposures": [
        {"id": "S1", "lot": "P-7", "day": 5, "center": "East"},
        {"id": "S2", "lot": "P-7", "day": 13, "center": "East"},
        {"id": "S3", "lot": "P-9", "day": 16, "center": "North"},
    ],
    "watermark": 21,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_exposure_clock_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "observed.0.id") == "S1"
    assert value_at(data, "after_watermark") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_future_impressions_do_not_enter_sample_stream(inputs):
    change = {"watermark": 12}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "observed.0.id") == "S1"
    assert value_at(data, "after_watermark") == ["S2", "S3"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_exact_watermark_admits_exposure(inputs):
    change = {"watermark": 13}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "observed.1.id") == "S2"
    assert value_at(data, "after_watermark") == ["S3"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_empty_recommendation_has_empty_clock(inputs):
    change = {"exposures": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "observed") == []
    assert value_at(data, "after_watermark") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_exposures_is_a_contract_failure(inputs):
    inputs.pop("exposures")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "exposure_clock"
    assert invalid.value.fields == [{"field": "exposures", "kind": "missing"}]
    assert "exposures" in schema()["required"]


def test_reinspection_preserves_the_original_document(inputs):
    original = deepcopy(inputs)
    first = inspect(inputs)
    reordered = dict(reversed(tuple(inputs.items())))
    second = inspect({**reordered, "unrelated_document_reference": "R-extern"})
    assert first == second
    assert inputs == original
    assert len(first["input_sha256"]) == 64
    assert len(first["output_sha256"]) == 64


def test_result_edits_do_not_contaminate_a_second_review(inputs):
    prior = inspect(inputs)
    expected = deepcopy(prior)
    prior["data"].clear()
    prior["observations"].clear()
    assert inspect(inputs) == expected
    assert set(expected["inputs"]) == inputs.keys()
