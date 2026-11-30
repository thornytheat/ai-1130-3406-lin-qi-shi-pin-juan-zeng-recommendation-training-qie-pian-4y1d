from .contracts import PickupLabels
from collections import defaultdict


def calculate(request: PickupLabels) -> dict:
    featured = request.featured
    pickups = request.pickups
    watermark = request.watermark
    window = request.window
    by_exposure = defaultdict(set)
    for event in pickups:
        by_exposure[event["exposure"]].add(event["day"])
    labeled, pending = [], []
    for row in featured:
        start, due = row["day"], row["day"] + window
        if due > watermark:
            pending.append({"id": row["id"], "observe_until": due})
            continue
        valid = sorted(day for day in by_exposure[row["id"]] if start <= day <= due)
        labeled.append(
            row | {"label": int(bool(valid)), "label_day": valid[0] if valid else None}
        )
    return {"labeled": labeled, "unmatured": pending}


def make_pickup_labels_receipt(request: PickupLabels, output: dict) -> dict:
    if not (len(output["labeled"]) + len(output["unmatured"]) == len(request.featured)):
        raise ValueError("pickup_labels 结果无法与业务输入对账")
    return {
        "positives": sum(x["label"] for x in output["labeled"]),
        "labels_pending_window": output["unmatured"],
        "confirmed_pickup_ids": [
            row["id"] for row in output["labeled"] if row["label"]
        ],
        "uncollected_food_ids": [
            row["id"] for row in output["labeled"] if not row["label"]
        ],
        "measured_pickup_delay": {
            r["id"]: r["label_day"] - r["day"] for r in output["labeled"] if r["label"]
        },
        "window_matures_at": min(
            (row["observe_until"] for row in output["unmatured"]), default=None
        ),
        "rejected_unobserved_pickups": sorted(
            {row["exposure"] for row in request.pickups}
            - {row["id"] for row in request.featured}
        ),
    }
