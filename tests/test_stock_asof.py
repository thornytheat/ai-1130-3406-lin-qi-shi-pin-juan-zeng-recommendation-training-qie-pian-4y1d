from copy import deepcopy

import pytest

from pantry_pit.stock_asof.contracts import StageInputError
from pantry_pit.stock_asof.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "observed": [
        {"center": "East", "day": 5, "id": "S1", "lot": "P-7"},
        {"center": "East", "day": 13, "id": "S2", "lot": "P-7"},
        {"center": "North", "day": 16, "id": "S3", "lot": "P-9"},
    ],
    "snapshots": [
        {"lot": "P-7", "effective": 4, "known": 4, "units": 20},
        {"lot": "P-7", "effective": 5, "known": 8, "units": 2},
        {"lot": "P-9", "effective": 16, "known": 16, "units": 3},
    ],
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_stock_asof_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "featured.0.available_units") == 20
    assert value_at(data, "featured.1.available_units") == 2
    assert value_at(data, "missing_snapshot") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_late_memo_does_not_backfill_prior_lookup(inputs):
    change = {"snapshots": [{"lot": "P-7", "effective": 4, "known": 8, "units": 20}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "featured.0.id") == "S2"
    assert value_at(data, "missing_snapshot") == ["S1", "S3"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_valid_zero_stock_remains_explicit_feature(inputs):
    change = {"snapshots": [{"lot": "P-7", "effective": 4, "known": 4, "units": 0}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "featured.0.available_units") == 0
    assert value_at(data, "missing_snapshot") == ["S3"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_no_snapshot_is_quarantined(inputs):
    change = {"snapshots": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "featured") == []
    assert value_at(data, "missing_snapshot") == ["S1", "S2", "S3"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_observed_is_a_contract_failure(inputs):
    inputs.pop("observed")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "stock_asof"
    assert invalid.value.fields == [{"field": "observed", "kind": "missing"}]
    assert "observed" in schema()["required"]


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
