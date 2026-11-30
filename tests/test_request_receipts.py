import pytest

from pantry_pit.workflow import STAGES

from conftest import value_at


def test_service_routes_expose_every_business_contract(client):
    document = client.get("/openapi.json")
    assert document.status_code == 200
    paths = document.json()["paths"]
    assert "/api/run" in paths
    for stage in STAGES:
        assert f"/api/{stage}/inspect" in paths
        response = client.get(f"/api/{stage}/schema")
        assert response.status_code == 200
        schema = response.json()
        assert schema["stage"] == stage
        assert schema["required"]
        assert set(schema["required"]) == schema["fields"].keys()


@pytest.mark.parametrize("stage", STAGES)
def test_stage_endpoint_agrees_with_the_full_run(client, case, stage):
    inspection = client.post(f"/api/{stage}/inspect", json={})
    assert inspection.status_code == 200
    full_response = client.post("/api/run", json=case)
    assert full_response.status_code == 200
    expected = next(
        entry for entry in full_response.json()["stages"] if entry["stage"] == stage
    )
    assert inspection.json() == expected


def test_regular_case_yields_the_expected_business_decision(client):
    case_response = client.get("/api/scenarios/regular")
    assert case_response.status_code == 200
    response = client.post("/api/run", json=case_response.json()["values"])
    assert response.status_code == 200
    result = response.json()
    assert result["completed"] is True
    assert result["stage_count"] == 5
    for field, expected in {
        "decision": "sign-snapshot",
        "handoff.training_count": 1,
        "handoff.validation_count": 2,
    }.items():
        assert value_at(result["result"], field) == expected


def test_exception_example_is_a_valid_document_with_a_distinct_decision(
    client, exception_case, case
):
    baseline = client.post("/api/run", json=case).json()["result"]
    response = client.post("/api/run", json=exception_case)
    assert response.status_code == 200
    reply = response.json()
    assert reply["completed"] is True
    assert reply["result"]["decision"] != baseline["decision"]


def test_an_incomplete_case_returns_machine_readable_field_error(client, case):
    first = "exposures"
    del case[first]
    response = client.post("/api/run", json=case)
    assert response.status_code == 422
    assert response.json()["detail"] == {
        "code": "INVALID_DOCUMENT",
        "stage": None,
        "fields": [{"field": first, "kind": "missing"}],
    }


def test_stage_payload_failures_identify_the_module(client):
    name = "exposure_clock"
    response = client.post(f"/api/{name}/inspect", json={"values": {}})
    assert response.status_code == 422
    problem = response.json()["detail"]
    assert problem["stage"] == name
    assert problem["code"] == "STAGE_INPUT_REJECTED"
    assert problem["fields"]


def test_caller_can_request_a_prefix_and_validate_its_receipt(client, case):
    run = client.post(
        "/api/run", json=case, params={"stop_at": "exposure_clock"}
    ).json()
    assert run["completed"] is False
    assert run["stage_count"] == 1
    confirm = client.post("/api/verify", json={"receipt": run, "source": case})
    assert confirm.status_code == 200
    assert confirm.json()["valid"] is True
    assert confirm.json()["source_checked"] is True


def test_unknown_stage_does_not_start_processing(client, case):
    response = client.post("/api/run", json=case, params={"stop_at": "obsolete"})
    assert response.status_code == 404
    assert response.json()["detail"]["stage"] == "obsolete"


from copy import deepcopy

import pytest

from pantry_pit.receipt import digest, verify
from pantry_pit.workflow import STAGES, WorkflowError, known_fields, probe, run


def test_decision_is_deterministic_under_key_reordering(case):
    permuted = dict(reversed(list(case.items())))
    initial = deepcopy(case)
    first = run(case)
    second = run(permuted)
    assert case == initial
    assert first["receipt_sha256"] == second["receipt_sha256"]
    assert first["source_sha256"] == digest(initial)
    assert first["result"] == second["result"]
    assert list(STAGES) == [record["stage"] for record in first["stages"]]


def test_mutated_stage_result_is_identified_when_rechecking(case):
    sealed = run(case)
    sealed["stages"][0]["data"]["forged_fact"] = True
    explanation = verify(sealed, case)
    assert explanation["valid"] is False
    assert explanation["receipt_match"] is False
    assert explanation["source_match"] is True
    assert explanation["damaged_stages"] == ["exposure_clock"]


def test_verification_distinguishes_source_amendment_from_receipt_damage(case):
    sealed = run(case)
    replacement = {**case, "new_fact": "recorded elsewhere"}
    status = verify(sealed, replacement)
    assert status["valid"] is False
    assert status["receipt_match"] is True
    assert status["source_checked"] is True
    assert status["source_match"] is False
    assert status["damaged_stages"] == []


def test_undeclared_fields_cannot_replace_a_stage_result(case):
    accidental = {**case, "decision": "signed-off"}
    with pytest.raises(WorkflowError) as problem:
        run(accidental)
    assert problem.value.code == "INVALID_DOCUMENT"
    assert problem.value.fields == [{"field": "decision", "kind": "unexpected"}]
    assert sorted(case) == known_fields()


def test_workflow_stage_output_matches_independent_probe(case):
    stage = "donation_samples"
    result = run(case)
    derived = probe(stage, None)
    assert derived["data"] == result["result"]
    assert derived["output_sha256"] == result["stages"][-1]["output_sha256"]
    assert result["completed"] is True


def test_amendment_replays_both_independently_and_identifies_the_first_change(
    client, case, exception_case
):
    comparison = client.post(
        "/api/compare", json={"original": case, "amendment": exception_case}
    )
    assert comparison.status_code == 200
    report = comparison.json()
    before, after = run(case), run(exception_case)
    assert report["decisions_differ"] is True
    assert report["before"] == before["result"]
    assert report["after"] == after["result"]
    assert report["first_changed_stage"] == report["changes"][0]["stage"]
    assert report["changes"][-1]["stage"] == "donation_samples"


def test_equivalent_documents_do_not_create_an_amendment(client, case):
    comparison = client.post(
        "/api/compare",
        json={"original": case, "amendment": dict(reversed(tuple(case.items())))},
    )
    assert comparison.status_code == 200
    assert comparison.json()["changes"] == []
    assert comparison.json()["first_changed_stage"] is None
    assert comparison.json()["decisions_differ"] is False
