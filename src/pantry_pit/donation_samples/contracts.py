from collections.abc import Mapping
from typing import Self

from pydantic import (
    BaseModel,
    ConfigDict,
    JsonValue,
    StrictInt,
    StrictStr,
    ValidationError,
    model_validator,
)


from typing_extensions import TypedDict


POLICY = "训练与验证均具备样本时签发，并附隔离原因和可追溯摘要。"
STAGE = "donation_samples"


class TrainRowsValueItem(TypedDict):
    available_units: StrictInt
    center: StrictStr
    day: StrictInt
    id: StrictStr
    label: StrictInt
    label_day: StrictInt
    lot: StrictStr
    stock_seen_day: StrictInt


class EvalRowsValueItem(TypedDict):
    available_units: StrictInt
    center: StrictStr
    day: StrictInt
    id: StrictStr
    label: StrictInt
    label_day: JsonValue
    lot: StrictStr
    stock_seen_day: StrictInt


class UnmaturedValueItem(TypedDict):
    id: StrictStr
    observe_until: StrictInt


class DonationSamples(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    train_rows: list[TrainRowsValueItem]
    eval_rows: list[EvalRowsValueItem]
    embargo_rows: list[JsonValue]
    missing_snapshot: list[StrictStr]
    unmatured: list[UnmaturedValueItem]

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            not ({x["id"] for x in self.train_rows} & {x["id"] for x in self.eval_rows})
        ):
            raise ValueError("两个分片的曝光编号不得重合")
        if not (
            set(self.embargo_rows).isdisjoint(
                {r["id"] for r in self.train_rows} | {r["id"] for r in self.eval_rows}
            )
        ):
            raise ValueError("冷却隔离样本不能混进训练验证")
        if not (
            set(self.missing_snapshot).isdisjoint({x["id"] for x in self.unmatured})
        ):
            raise ValueError("无库存快照的曝光不进入领取标签计算")
        if not (
            all(row["label"] in (0, 1) for row in self.train_rows + self.eval_rows)
        ):
            raise ValueError("可交付捐赠分片只接受二值标签")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> DonationSamples:
    try:
        return DonationSamples.model_validate(values)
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
    model = DonationSamples.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
