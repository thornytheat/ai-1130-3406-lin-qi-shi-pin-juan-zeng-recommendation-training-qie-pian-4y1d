from copy import deepcopy

import pytest

from pantry_pit.donation_samples.contracts import StageInputError
from pantry_pit.donation_samples.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "train_rows": [
        {
            "available_units": 20,
            "center": "East",
            "day": 5,
            "id": "S1",
            "label": 1,
            "label_day": 9,
            "lot": "P-7",
            "stock_seen_day": 4,
        }
    ],
    "eval_rows": [
        {
            "available_units": 2,
            "center": "East",
            "day": 13,
            "id": "S2",
            "label": 0,
            "label_day": None,
            "lot": "P-7",
            "stock_seen_day": 8,
        },
        {
            "available_units": 3,
            "center": "North",
            "day": 16,
            "id": "S3",
            "label": 0,
            "label_day": None,
            "lot": "P-9",
            "stock_seen_day": 16,
        },
    ],
    "embargo_rows": [],
    "missing_snapshot": [],
    "unmatured": [],
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_donation_samples_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "decision") == "sign-snapshot"
    assert value_at(data, "handoff.training_count") == 1
    assert value_at(data, "handoff.validation_count") == 2
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_empty_evaluation_cannot_release_snapshot(inputs):
    change = {"eval_rows": []}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "decision") == "hold-snapshot"
    assert value_at(data, "handoff.checksum") == None
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_features_keep_reason_separate(inputs):
    change = {"missing_snapshot": ["S9"]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "handoff.quarantine.0.reason") == "missing-feature"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_future_label_keeps_distinct_quarantine(inputs):
    change = {"unmatured": [{"id": "S8", "observe_until": 24}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "handoff.quarantine.0.reason") == "unmatured-label"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_train_rows_is_a_contract_failure(inputs):
    inputs.pop("train_rows")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "donation_samples"
    assert invalid.value.fields == [{"field": "train_rows", "kind": "missing"}]
    assert "train_rows" in schema()["required"]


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
