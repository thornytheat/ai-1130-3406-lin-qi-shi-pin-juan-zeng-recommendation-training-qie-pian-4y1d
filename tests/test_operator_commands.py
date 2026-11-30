import io
import json

from pantry_pit.cli import main
from pantry_pit.workflow import run


def test_decision_subcommand_reads_stdin_and_uses_the_same_business_pipeline(
    case, monkeypatch, capsys
):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(case)))
    status = main(["assemble-samples", "--input", "-"])
    captured = capsys.readouterr()
    assert status == 0
    assert captured.err == ""
    assert json.loads(captured.out) == run(case)


def test_replay_emits_summary_without_losing_the_decision(capsys, exception_case):
    status = main(["assemble-samples", "--case", "exception", "--summary"])
    output = json.loads(capsys.readouterr().out)
    expected = run(exception_case)
    assert status == 0
    assert set(output) == {"completed", "result", "receipt_sha256"}
    assert output["result"] == expected["result"]
    assert output["receipt_sha256"] == expected["receipt_sha256"]


def test_verification_detects_a_modified_receipt(case, tmp_path, capsys):
    receipt = run(case)
    receipt["receipt_sha256"] = "0" * 64
    receipt_path = tmp_path / "decision.json"
    receipt_path.write_text(json.dumps(receipt))
    code = main(["verify", str(receipt_path)])
    assert code == 1
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["receipt_match"] is False
    assert inspected["source_checked"] is False


def test_malformed_file_is_reported_as_structured_error(tmp_path, capsys):
    source = tmp_path / "bad.json"
    source.write_text('{"entry":')
    status = main(["assemble-samples", "--input", str(source)])
    streams = capsys.readouterr()
    assert status == 2
    assert streams.out == ""
    assert json.loads(streams.err)["error"] == "无法读取 JSON 单据"


def test_inspect_subcommand_lists_independent_stage_outputs(capsys):
    status = main(["inspect", "exposure_clock"])
    artifact = json.loads(capsys.readouterr().out)
    assert status == 0
    assert artifact["stage"] == "exposure_clock"
    assert artifact["inputs"]
    assert artifact["outputs"] == sorted(artifact["data"])


import io

import pytest

from pantry_pit.documents import (
    DocumentError,
    MAX_DOCUMENT_CHARS,
    read_file,
    read_scenario,
    read_stream,
)


def test_duplicate_nested_fields_are_rejected_before_ingestion():
    with pytest.raises(DocumentError, match="重复字段"):
        read_stream(io.StringIO('{"outer": {"id": 1, "id": 2}}'))


@pytest.mark.parametrize("postfix", ["NaN", "Infinity", "-Infinity"])
def test_json_non_finite_values_are_rejected(postfix):
    with pytest.raises(DocumentError, match="无效数值"):
        read_stream(io.StringIO('{"value":' + postfix + "}"))


def test_array_cannot_stand_in_for_a_business_document():
    with pytest.raises(DocumentError, match="根节点"):
        read_stream(io.StringIO('[{"one": 1}]'))


def test_payload_limit_is_checked_before_json_parsing():
    binary_body = " " * (MAX_DOCUMENT_CHARS + 1)
    with pytest.raises(DocumentError, match="超过允许大小"):
        read_stream(io.StringIO(binary_body))


def test_file_loader_accepts_utf8_bom_from_export_tools(tmp_path):
    path = tmp_path / "utf8.json"
    path.write_text('{"柜台": "临时受理"}', encoding="utf-8-sig")
    assert read_file(path) == {"柜台": "临时受理"}


def test_demo_scenario_names_are_finite_and_cannot_escape_data_directory():
    with pytest.raises(DocumentError, match="找不到业务单据"):
        read_scenario("../../outside")
