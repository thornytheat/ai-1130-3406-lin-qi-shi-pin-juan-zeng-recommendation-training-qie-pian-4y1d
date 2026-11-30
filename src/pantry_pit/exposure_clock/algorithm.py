from .contracts import ExposureClock


def calculate(request: ExposureClock) -> dict:
    exposures = request.exposures
    watermark = request.watermark
    observed, future = [], []
    for row in sorted(exposures, key=lambda x: (x["day"], x["id"])):
        if row["day"] <= watermark:
            observed.append(row)
        else:
            future.append(row["id"])
    return {"observed": observed, "after_watermark": future}


def make_exposure_clock_receipt(request: ExposureClock, output: dict) -> dict:
    if not (
        len(output["observed"]) + len(output["after_watermark"])
        == len(request.exposures)
    ):
        raise ValueError("exposure_clock 结果无法与业务输入对账")
    return {
        "visible": len(output["observed"]),
        "recommendations_by_center": {
            tag: sum(x["center"] == tag for x in output["observed"])
            for tag in sorted({r["center"] for r in output["observed"]})
        },
        "late_exposure_ids": output["after_watermark"],
        "first_visible_recommendation": min(
            (row["day"] for row in output["observed"]), default=None
        ),
        "distinct_food_lots": len({row["lot"] for row in output["observed"]}),
        "pending_centers": sorted(
            {
                r["center"]
                for r in request.exposures
                if r["id"] in output["after_watermark"]
            }
        ),
        "computed_against_day": request.watermark,
    }
