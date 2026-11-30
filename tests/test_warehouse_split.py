from copy import deepcopy

import pytest

from pantry_pit.warehouse_split.contracts import StageInputError
from pantry_pit.warehouse_split.service import execute, inspect, schema
from conftest import value_at


DOCUMENT = {
    "labeled": [
        {
            "available_units": 20,
            "center": "East",
            "day": 5,
            "id": "S1",
            "lot": "P-7",
            "stock_seen_day": 4,
            "label": 1,
            "label_day": 9,
        },
        {
            "available_units": 2,
            "center": "East",
            "day": 13,
            "id": "S2",
            "lot": "P-7",
            "stock_seen_day": 8,
            "label": 0,
            "label_day": None,
        },
        {
            "available_units": 3,
            "center": "North",
            "day": 16,
            "id": "S3",
            "lot": "P-9",
            "stock_seen_day": 16,
            "label": 0,
            "label_day": None,
        },
    ],
    "split_day": 12,
    "window": 4,
}


@pytest.fixture
def inputs():
    return deepcopy(DOCUMENT)


def test_warehouse_split_reconciles_reference_document(inputs):
    data = execute(inputs)
    assert value_at(data, "train_rows.0.id") == "S1"
    assert value_at(data, "eval_rows.0.id") == "S2"
    assert value_at(data, "embargo_rows") == []
    recorded = inspect(inputs)
    assert recorded["data"] == data
    assert recorded["observations"]


def test_label_interval_touching_split_is_held_out(inputs):
    change = {"split_day": 9}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "train_rows") == []
    assert value_at(data, "embargo_rows") == ["S1"]
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_exact_split_belongs_to_holdout(inputs):
    change = {"split_day": 5}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "train_rows") == []
    assert value_at(data, "eval_rows.0.id") == "S1"
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_later_split_retains_mature_early_examples(inputs):
    change = {"split_day": 30}
    inputs.update(change)
    data = execute(inputs)
    assert value_at(data, "train_rows.2.id") == "S3"
    assert value_at(data, "eval_rows") == []
    reviewed = inspect(inputs)
    assert reviewed["data"] == data
    assert reviewed["outputs"] == sorted(data)


def test_missing_labeled_is_a_contract_failure(inputs):
    inputs.pop("labeled")
    with pytest.raises(StageInputError) as invalid:
        execute(inputs)
    assert invalid.value.stage == "warehouse_split"
    assert invalid.value.fields == [{"field": "labeled", "kind": "missing"}]
    assert "labeled" in schema()["required"]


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
