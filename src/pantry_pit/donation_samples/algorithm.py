from .contracts import DonationSamples
from hashlib import sha256
import json


def snapshot_checksum(train_rows, eval_rows) -> str | None:
    if not (train_rows and eval_rows):
        return None
    snapshot = {"training": train_rows, "validation": eval_rows}
    return sha256(json.dumps(snapshot, sort_keys=True).encode()).hexdigest()


def calculate(request: DonationSamples) -> dict:
    train_rows = request.train_rows
    eval_rows = request.eval_rows
    embargo_rows = request.embargo_rows
    missing_snapshot = request.missing_snapshot
    unmatured = request.unmatured
    authorized = bool(train_rows and eval_rows)
    quarantine = [{"id": item, "reason": "split-embargo"} for item in embargo_rows]
    quarantine += [
        {"id": item, "reason": "missing-feature"} for item in missing_snapshot
    ]
    quarantine += [{"id": row["id"], "reason": "unmatured-label"} for row in unmatured]
    snapshot = {"training": train_rows, "validation": eval_rows}
    checksum = snapshot_checksum(train_rows, eval_rows)
    return {
        "decision": "sign-snapshot" if authorized else "hold-snapshot",
        "reason": "train-and-validation-present" if authorized else "partition-empty",
        "handoff": snapshot
        | {
            "checksum": checksum,
            "quarantine": sorted(quarantine, key=lambda x: x["id"]),
            "training_count": len(train_rows),
            "validation_count": len(eval_rows),
        },
    }


def make_donation_samples_receipt(request: DonationSamples, output: dict) -> dict:
    if not (
        (output["decision"] == "sign-snapshot")
        == (bool(request.train_rows) and bool(request.eval_rows))
    ):
        raise ValueError("donation_samples 结果无法与业务输入对账")
    return {
        "isolated": len(output["handoff"]["quarantine"]),
        "snapshot_checksum": output["handoff"]["checksum"],
        "held_feature_count": len(request.missing_snapshot),
        "unsettled_label_count": len(request.unmatured),
        "embargo_reason_count": len(request.embargo_rows),
        "coverage_by_distribution_center": sorted(
            {e["center"] for e in request.train_rows + request.eval_rows}
        ),
        "training_validation_lot_intersection": sorted(
            {r["lot"] for r in request.train_rows}
            & {r["lot"] for r in request.eval_rows}
        ),
    }
