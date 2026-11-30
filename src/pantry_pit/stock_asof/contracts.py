from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = "候选库存同时要求实效和公告可见时点不晚于曝光，并将缺失与零库存分开。"
STAGE = "stock_asof"


class ObservedValueItem(TypedDict):
    center: StrictStr
    day: StrictInt
    id: StrictStr
    lot: StrictStr


class SnapshotsValueItem(TypedDict):
    effective: StrictInt
    known: StrictInt
    lot: StrictStr
    units: StrictInt


class StockAsof(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    observed: list[ObservedValueItem]
    snapshots: list[SnapshotsValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            len({(r["lot"], r["effective"], r["known"]) for r in self.snapshots})
            == len(self.snapshots)
            and all(s["units"] >= 0 for s in self.snapshots)
        ):
            raise ValueError("不允许重复库存时点或负库存")
        if not (all(r["effective"] >= 0 and r["known"] >= 0 for r in self.snapshots)):
            raise ValueError("库存实效和可见日期均不得为负")
        if not (len({r["id"] for r in self.observed}) == len(self.observed)):
            raise ValueError("同一捐赠曝光不得多次补齐特征")
        if not (all(snap["lot"].strip() for snap in self.snapshots)):
            raise ValueError("库存快照须能关联捐赠批次")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> StockAsof:
    try:
        return StockAsof.model_validate(values)
    except ValidationError as error:
        issues = [
            dict(
                field=".".join(map(str, item["loc"])) or "business_data",
                kind=item["type"],
            )
            for item in error.errors(
                include_input=False, include_context=False, include_url=False
            )
        ]
        for item, issue in zip(error.errors(include_input=False), issues, strict=True):
            if not item["loc"]:
                issue["detail"] = item["msg"]
        raise StageInputError(issues) from error


def inventory() -> dict:
    model = StockAsof.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
