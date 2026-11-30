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


POLICY = "按日期切分，同时隔离训练尾部与验证期重叠的标签观察窗。"
STAGE = "warehouse_split"


class LabeledValueItem(TypedDict):
    available_units: StrictInt
    center: StrictStr
    day: StrictInt
    id: StrictStr
    label: StrictInt
    label_day: StrictInt | None
    lot: StrictStr
    stock_seen_day: StrictInt


class WarehouseSplit(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    labeled: list[LabeledValueItem]
    split_day: StrictInt
    window: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (self.split_day >= 0 and self.window >= 1):
            raise ValueError("切分日与观察窗范围非法")
        if not (
            all(
                r["label"] in (0, 1)
                and bool(r["label"]) == (r["label_day"] is not None)
                for r in self.labeled
            )
        ):
            raise ValueError("二值标签与领取日期不一致")
        if not (len({r["id"] for r in self.labeled}) == len(self.labeled)):
            raise ValueError("同一曝光只可输出一个监督标记")
        if not (
            all(
                o["label_day"] is None or o["label_day"] >= o["day"]
                for o in self.labeled
            )
        ):
            raise ValueError("领取正例不能早于配对展示")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> WarehouseSplit:
    try:
        return WarehouseSplit.model_validate(values)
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
    model = WarehouseSplit.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
