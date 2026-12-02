"""Validated inputs to the application workflows."""

from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from passage.contracts.analysis import PermittedChange, ScenarioChange
from passage.contracts.common import NonEmpty, ReviewStatus, Timestamp, Versioned, WorldVersion
from passage.contracts.geometry import CalibrationMarker, ObstacleMarker


class QueuedCommand(Versioned):
    expected_world_version: WorldVersion
    idempotency_key: NonEmpty | None = Field(default=None, max_length=128)


DocumentRole = Literal["PROCUREMENT", "SCHEDULE", "DATASHEET", "CONNECTIVITY", "ETA_UPDATE", "EVIDENCE"]


class ImportCommand(QueuedCommand):
    artifact_ids: list[UUID] = Field(min_length=1, max_length=32)
    options: dict[str, JsonValue] = Field(default_factory=dict)
    document_roles: dict[UUID, DocumentRole] = Field(default_factory=dict)

    @model_validator(mode="after")
    def distinct_artifacts(self) -> "ImportCommand":
        if len(set(self.artifact_ids)) != len(self.artifact_ids):
            raise ValueError("Import artifact IDs must be distinct")
        if self.document_roles.keys() - set(self.artifact_ids):
            raise ValueError("Document roles must refer to artifacts in this import")
        return self


class AnalysisCommand(QueuedCommand):
    effective_at: Timestamp | None = None
    entity_ids: list[UUID] = Field(default_factory=list, max_length=100)


class CaptureCommand(Versioned):
    expected_version: WorldVersion
    artifact_id: UUID
    observed_at: Timestamp
    calibration_markers: list[CalibrationMarker] = Field(default_factory=list, max_length=32)
    entity_hints: list[UUID] = Field(default_factory=list, max_length=32)
    obstacle_marker: ObstacleMarker | None = None


class CaptureProfile(Versioned):
    calibration_markers: list[CalibrationMarker] = Field(min_length=4, max_length=32)
    obstacle_marker: ObstacleMarker | None = None


class ScenarioCommand(Versioned):
    parent_version: WorldVersion
    changes: list[ScenarioChange] = Field(min_length=1, max_length=20)


class ScenarioRunCommand(Versioned):
    expected_version: WorldVersion
    allowed_actions: list[Literal["UPDATE_ETA", "RESCHEDULE_ACTIVITY"]] | None = None
    objective: list[NonEmpty] = Field(
        default_factory=lambda: ["project_finish", "schedule_disruption"], min_length=1, max_length=2,
    )
    permitted_windows: list[PermittedChange] = Field(default_factory=list, max_length=32)
    candidate_ids: list[UUID] = Field(default_factory=list, max_length=19)


class UpdateEventCommand(QueuedCommand):
    change: ScenarioChange


class MatchReviewRecord(Versioned):
    artifact_id: UUID
    candidate_entity_ids: list[UUID]
    evidence: list[dict[str, JsonValue]]
    message: str
    extraction_candidate: dict[str, JsonValue] | None = None
    review_status: ReviewStatus = "REVIEW_REQUIRED"
    review_event_id: UUID | None = None
    corrected_artifact_id: UUID | None = None
    replacement_job_id: UUID | None = None


class MatchCorrectionCommand(Versioned):
    expected_version: WorldVersion
    artifact_id: UUID
