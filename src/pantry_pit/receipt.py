from hashlib import sha256
import json

FORMAT = "pantry_pit/v1"


def digest(value):
    raw = json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return sha256(raw.encode()).hexdigest()


def seal(inputs, stages, result, *, completed):
    proof = dict(
        format=FORMAT,
        source_sha256=digest(inputs),
        stages=stages,
        stage_count=len(stages),
        completed=completed,
        result=result,
    )
    return proof | {"receipt_sha256": digest(proof)}


def verify(receipt, inputs=None):
    document = receipt.copy()
    claim = document.pop("receipt_sha256", None)
    trace = document["stages"]
    if not trace:
        raise ValueError("收据缺少阶段凭据")
    tampered = [
        item["stage"] for item in trace if digest(item["data"]) != item["output_sha256"]
    ]
    signed = digest(document) == claim
    source_matches = inputs is None or digest(inputs) == document["source_sha256"]
    expected = (FORMAT, len(trace), trace[-1]["data"])
    actual = (
        document.get("format"),
        document.get("stage_count"),
        document.get("result"),
    )
    return dict(
        valid=signed and source_matches and actual == expected and not tampered,
        receipt_match=signed,
        source_checked=inputs is not None,
        source_match=source_matches,
        damaged_stages=tampered,
    )
