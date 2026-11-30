from .contracts import StockAsof
from collections import defaultdict


def calculate(request: StockAsof) -> dict:
    observed = request.observed
    snapshots = request.snapshots
    by_lot = defaultdict(list)
    for snap in snapshots:
        by_lot[snap["lot"]].append(snap)
    featured, missing = [], []
    for row in observed:
        past = [
            s
            for s in by_lot[row["lot"]]
            if max(s["effective"], s["known"]) <= row["day"]
        ]
        if not past:
            missing.append(row["id"])
            continue
        latest = max(past, key=lambda s: (s["effective"], s["known"]))
        featured.append(
            row
            | {"available_units": latest["units"], "stock_seen_day": latest["known"]}
        )
    return {"featured": featured, "missing_snapshot": missing}


def make_stock_asof_receipt(request: StockAsof, output: dict) -> dict:
    if not (
        len(output["featured"]) + len(output["missing_snapshot"])
        == len(request.observed)
    ):
        raise ValueError("stock_asof 结果无法与业务输入对账")
    return {
        "joined": len(output["featured"]),
        "featureless_exposures": output["missing_snapshot"],
        "available_units_at_serving": {
            row["id"]: row["available_units"] for row in output["featured"]
        },
        "empty_inventory_records": [
            row["id"] for row in output["featured"] if row["available_units"] == 0
        ],
        "stock_visibility_lags": {
            row["id"]: row["day"] - row["stock_seen_day"] for row in output["featured"]
        },
        "feature_joined_lots": sorted({r["lot"] for r in output["featured"]}),
        "published_stock_updates": len(request.snapshots),
    }
