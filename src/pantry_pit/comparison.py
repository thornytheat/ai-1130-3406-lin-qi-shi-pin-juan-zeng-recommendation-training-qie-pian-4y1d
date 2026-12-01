from .takeover import _order_from_receipts
from .workflow import run


def compare(original: dict, amendment: dict) -> dict:
    baseline, revised = run(original), run(amendment)
    entries = []
    for prior, update in zip(baseline["stages"], revised["stages"], strict=True):
        if prior["output_sha256"] != update["output_sha256"]:
            entries.append(
                {
                    "stage": prior["stage"],
                    "before": prior["data"],
                    "after": update["data"],
                }
            )
    before, after = baseline["result"], revised["result"]
    return dict(
        before=before,
        after=after,
        changes=entries,
        first_changed_stage=entries[0]["stage"] if entries else None,
        decisions_differ=before["decision"] != after["decision"],
        action=business_action(before, after),
        takeover=_order_from_receipts(original, amendment, baseline, revised),
    )


def business_action(before, after):
    previous = before["handoff"]["checksum"]
    current = after["handoff"]
    blocked = {}
    for entry in current["quarantine"]:
        blocked.setdefault(entry["reason"], []).append(entry["id"])
    mode = (
        "wait-for-labels"
        if not current["checksum"]
        else "keep-snapshot"
        if previous == current["checksum"]
        else "register-snapshot"
    )
    return {
        "pipeline_action": mode,
        "registered_checksum": current["checksum"],
        "superseded_checksum": previous
        if previous and current["checksum"] and previous != current["checksum"]
        else None,
        "quarantine_by_reason": blocked,
    }
