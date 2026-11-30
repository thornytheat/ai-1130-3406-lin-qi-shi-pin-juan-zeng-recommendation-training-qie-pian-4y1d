from copy import deepcopy

import pytest

from pantry_pit.pickup_labels.contracts import StageInputError
from pantry_pit.pickup_labels.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "featured": [
        {
            "center": "East",
            "day": 5,
            "id": "S1",
            "lot": "P-7",
            "available_units": 20,
            "stock_seen_day": 4,
        },
        {
            "center": "East",
            "day": 13,
            "id": "S2",
            "lot": "P-7",
            "available_units": 2,
            "stock_seen_day": 8,
        },
        {
            "center": "North",
            "day": 16,
            "id": "S3",
            "lot": "P-9",
            "available_units": 3,
            "stock_seen_day": 16,
        },
    ],
    "pickups": [{"exposure": "S1", "day": 9}, {"exposure": "S2", "day": 18}],
    "watermark": 21,
    "window": 4,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_pickup_labels_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "labeled.0.label") == 1
    assert value_at(data, "labeled.0.label_day") == 9
    assert value_at(data, "labeled.1.label") == 0
    assert value_at(data, "unmatured") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_unsafely_early_negative_is_withheld(inputs):
    change = {"watermark": 9}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "labeled.0.label") == 1
    assert value_at(data, "unmatured.0.id") == "S2"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_earlier_event_cannot_assign_a_positive(inputs):
    change = {"pickups": [{"exposure": "S1", "day": 4}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "labeled.0.label") == 0
    assert value_at(data, "labeled.0.label_day") == None
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_repeated_log_rows_do_not_repeat_label(inputs):
    change = {"pickups": [{"exposure": "S1", "day": 9}, {"exposure": "S1", "day": 9}]}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "labeled.0.label") == 1
    assert value_at(data, "labeled.0.label_day") == 9
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_featured_is_a_contract_failure(inputs):
    inputs.pop("featured")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "pickup_labels"
    assert invalid.value.fields == [{"field": "featured", "kind": "missing"}]
    assert "featured" in schema()["required"]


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
