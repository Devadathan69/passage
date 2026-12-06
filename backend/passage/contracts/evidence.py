"""Immutable artifact metadata and versioned source locators."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .common import Contract, NonEmpty, ProjectScoped, TimeInterval, Timestamp


class WholeArtifact(Contract):
    type: Literal["artifact"] = "artifact"


class TextSpan(Contract):
    type: Literal["text_span"]
    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def check_order(self) -> "TextSpan":
        if self.end <= self.start:
            raise ValueError("The text span must contain at least one character")
        return self


class PageLocator(Contract):
    type: Literal["page"]
    page: int = Field(ge=1)


class RowLocator(Contract):
    type: Literal["row"]
    row: int = Field(ge=1)
    sheet: str | None = None


class EntityLocator(Contract):
    type: Literal["entity"]
    entity_id: UUID
    ifc_global_id: NonEmpty | None = None


class PhotoRegion(Contract):
    type: Literal["photo_region"]
    x_px: int = Field(ge=0)
    y_px: int = Field(ge=0)
    width_px: int = Field(gt=0)
    height_px: int = Field(gt=0)


class TimeLocator(Contract):
    type: Literal["time_interval"]
    interval: TimeInterval


EvidenceLocator = Annotated[
    TextSpan | PageLocator | RowLocator | EntityLocator | PhotoRegion | TimeLocator | WholeArtifact,
    Field(discriminator="type"),
]


class Artifact(ProjectScoped):
    artifact_id: UUID
    kind: Literal[
        "IFC", "GLB", "DOCUMENT", "SCHEDULE", "EMAIL", "PHOTO", "COMPUTATION_TRACE", "SOURCE"
    ]
    file_name: NonEmpty
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    mime_type: NonEmpty
    size_bytes: int = Field(ge=0)
    source: NonEmpty
    revision: int = Field(ge=1)
    uploaded_at: Timestamp
    synthetic: bool
    derived_from_artifact_id: UUID | None = None


class EvidenceReference(ProjectScoped):
    evidence_id: UUID
    artifact_id: UUID
    source_kind: NonEmpty
    locator: EvidenceLocator
    source_version: int = Field(ge=1)
