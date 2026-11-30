from pydantic import JsonValue

from .exposure_clock import service as exposure_clock
from .stock_asof import service as stock_asof
from .pickup_labels import service as pickup_labels
from .warehouse_split import service as warehouse_split
from .donation_samples import service as donation_samples
from .documents import read_scenario
from .receipt import seal

STAGES = {
    "exposure_clock": exposure_clock,
    "stock_asof": stock_asof,
    "pickup_labels": pickup_labels,
    "warehouse_split": warehouse_split,
    "donation_samples": donation_samples,
}
CASE_FIELDS = set(
    ["exposures", "pickups", "snapshots", "split_day", "watermark", "window"]
)


class WorkflowError(ValueError):
    def __init__(self, code, stage=None, fields=None):
        super().__init__(code)
        self.payload = dict(code=code, stage=stage, fields=fields or [])
        self.code = code
        self.fields = self.payload["fields"]


def known_fields():
    return sorted(CASE_FIELDS)


def run(
    values: dict[str, JsonValue], *, stop_at: str | None = None, summary: bool = False
):
    if difference := sorted(CASE_FIELDS ^ values.keys()):
        raise WorkflowError(
            "INVALID_DOCUMENT",
            fields=[
                dict(field=k, kind="missing" if k in CASE_FIELDS else "unexpected")
                for k in difference
            ],
        )
    if stop_at is not None and stop_at not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", stop_at)
    records, document = [], values.copy()
    for stage in STAGES:
        record = probe(stage, document)
        records.append(record)
        document.update(record["data"])
        if stage == stop_at:
            break
    receipt = seal(
        values, records, record["data"], completed=stage == "donation_samples"
    )
    return (
        {key: receipt[key] for key in ("result", "receipt_sha256", "completed")}
        if summary
        else receipt
    )


def probe(name, values=None):
    if name not in STAGES:
        raise WorkflowError("UNKNOWN_STAGE", name)
    if values is None:
        return run(read_scenario("regular"), stop_at=name)["stages"][-1]
    try:
        return STAGES[name].inspect(values)
    except ValueError as exc:
        raise WorkflowError(
            "STAGE_INPUT_REJECTED", name, getattr(exc, "fields", [])
        ) from exc
