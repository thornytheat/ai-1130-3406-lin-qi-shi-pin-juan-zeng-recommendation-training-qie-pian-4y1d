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


POLICY = "在观察水位截断曝光，保留未来曝光供补跑。"
STAGE = "exposure_clock"


class ExposuresValueItem(TypedDict):
    center: StrictStr
    day: StrictInt
    id: StrictStr
    lot: StrictStr


class ExposureClock(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, allow_inf_nan=False)

    exposures: list[ExposuresValueItem]
    watermark: StrictInt

    @model_validator(mode="after")
    def check_document(self) -> Self:
        if not (
            self.watermark >= 0
            and len({e["id"] for e in self.exposures}) == len(self.exposures)
        ):
            raise ValueError("曝光单号唯一且水位非负")
        if not (all(e["lot"].strip() and e["center"].strip() for e in self.exposures)):
            raise ValueError("捐赠曝光必须绑定批次和调配中心")
        if not (all(e["day"] >= 0 for e in self.exposures)):
            raise ValueError("发放食品曝光日不可为负")
        if not (all(row["id"].strip() for row in self.exposures)):
            raise ValueError("捐赠配对的曝光识别码不能为空")
        return self


class StageInputError(ValueError):
    def __init__(self, fields: list[dict[str, str]]):
        super().__init__(STAGE + " 输入无效")
        self.stage, self.fields = STAGE, fields


def decode(values: Mapping) -> ExposureClock:
    try:
        return ExposureClock.model_validate(values)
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
    model = ExposureClock.model_json_schema()
    return dict(
        stage=STAGE,
        policy=POLICY,
        fields=model["properties"],
        required=model["required"],
        definitions=model.get("$defs", {}),
    )
