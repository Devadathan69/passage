"""Wire conventions shared by the API, MCP and intelligence modules."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

SCHEMA_VERSION = "1.0"
WorldVersion = Annotated[int, Field(ge=0)]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
PositiveSI = Annotated[float, Field(gt=0, allow_inf_nan=False)]
NonNegativeSI = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Coordinate = Annotated[float, Field(allow_inf_nan=False)]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Point2 = tuple[Coordinate, Coordinate]
Point3 = tuple[Coordinate, Coordinate, Coordinate]
WorldLayer = Literal["BASELINE", "PLANNED", "OBSERVED", "INFERRED", "HYPOTHETICAL"]
ReviewStatus = Literal["UNREVIEWED", "REVIEW_REQUIRED", "APPROVED", "REJECTED"]
FactStatus = Literal["RECORDED", "OBSERVED", "EXTRACTED_CANDIDATE", "INFERRED", "HUMAN_REVIEWED"]
ResultStatus = Literal["COMPLETE", "REVIEW_REQUIRED", "INCONCLUSIVE", "NOT_IMPLEMENTED"]
ErrorCode = Literal[
    "NOT_IMPLEMENTED",
    "NOT_FOUND",
    "VALIDATION_ERROR",
    "CONFLICT",
    "UNAUTHORIZED",
    "FORBIDDEN",
    "UNAVAILABLE",
    "INTERNAL_ERROR",
    "HTTP_ERROR",
]


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC)


Timestamp = Annotated[AwareDatetime, AfterValidator(utc)]


def validate_timezone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ValueError("Use an IANA project timezone such as Asia/Kolkata") from error
    return value


Timezone = Annotated[NonEmpty, AfterValidator(validate_timezone)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Versioned(Contract):
    schema_version: Literal["1.0"] = SCHEMA_VERSION


class ProjectScoped(Versioned):
    project_id: UUID
    world_version: WorldVersion


class TimeInterval(Contract):
    start: Timestamp
    end: Timestamp

    @model_validator(mode="after")
    def check_order(self) -> "TimeInterval":
        if self.end <= self.start:
            raise ValueError("The interval end must follow its start")
        return self


class Validity(Contract):
    valid_from: Timestamp
    valid_to: Timestamp | None = None
    recorded_at: Timestamp

    @model_validator(mode="after")
    def check_order(self) -> "Validity":
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must follow valid_from")
        return self


class Confidence(Contract):
    score: Score
    kind: Literal["evidence_quality_heuristic"] = "evidence_quality_heuristic"
    calibrated_probability: Literal[False] = False
    basis: list[NonEmpty] = Field(min_length=1)
    components: dict[str, Score] = Field(default_factory=dict)


class ValidationIssue(Contract):
    path: list[str | int]
    code: str


class ErrorResponse(Versioned):
    status: Literal["ERROR"] = "ERROR"
    code: ErrorCode
    message: str
    request_id: str | None = None
    operation: str | None = None
    project_id: UUID | None = None
    world_version: WorldVersion | None = None
    details: list[ValidationIssue] = Field(default_factory=list)


class HealthResponse(Versioned):
    status: Literal["ok", "ready"]
