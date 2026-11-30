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


POLICY = "窗口末日可领取，观察不完整先待定；重复有效领取只编码一个正标签。"
STAGE = "pickup_labels"


class FeaturedValueItem(TypedDict):
    available_units: StrictInt
    center: StrictStr
    day: StrictInt
    id: StrictStr
    lot: StrictStr
    stock_seen_day: StrictInt


class PickupsValueItem(TypedDict):
    day: StrictInt
    exposure: StrictStr


class PickupLabels(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    featured: list[FeaturedValueItem]
    pickups: list[PickupsValueItem]
    watermark: StrictInt
    window: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (self.window >= 1):
            raise ValueError("领取观察窗口至少一天")
        if not (all(r["day"] >= 0 for r in self.pickups)):
            raise ValueError("领取日期不可为负")
        if not (all(r["stock_seen_day"] <= r["day"] for r in self.featured)):
            raise ValueError("已匹配库存必须可在曝光时看见")
        if not (len({r["id"] for r in self.featured}) == len(self.featured)):
            raise ValueError("超窗标签核验不能使用重复的捐赠曝光")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> PickupLabels:
    try:
        return PickupLabels.model_validate(values)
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
    model = PickupLabels.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
