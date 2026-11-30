from .contracts import WarehouseSplit


def calculate(request: WarehouseSplit) -> dict:
    labeled = request.labeled
    split_day = request.split_day
    window = request.window
    train, future, embargo = [], [], []
    for candidate in sorted(labeled, key=lambda e: (e["day"], e["id"])):
        if candidate["day"] >= split_day:
            future.append(candidate)
        elif candidate["day"] + window >= split_day:
            embargo.append(candidate["id"])
        else:
            train.append(candidate)
    return {"train_rows": train, "eval_rows": future, "embargo_rows": embargo}


def make_warehouse_split_receipt(request: WarehouseSplit, output: dict) -> dict:
    if not (
        len(output["train_rows"])
        + len(output["eval_rows"])
        + len(output["embargo_rows"])
        == len(request.labeled)
    ):
        raise ValueError("warehouse_split 结果无法与业务输入对账")
    return {
        "training": len(output["train_rows"]),
        "holdout": len(output["eval_rows"]),
        "split_cutoff_day": request.split_day,
        "training_latest_day": max(
            (r["day"] for r in output["train_rows"]), default=None
        ),
        "validating_earliest_day": min(
            (r["day"] for r in output["eval_rows"]), default=None
        ),
        "observed_positives_in_training": sum(
            row["label"] for row in output["train_rows"]
        ),
        "observed_positives_in_validation": sum(
            row["label"] for row in output["eval_rows"]
        ),
        "crossing_labels": output["embargo_rows"],
    }
