"""MCP request shapes. The service layer resolves IDs into computational inputs."""

from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue

from .analysis import DependencyProof, ImpactAnalysisResult, RecoveryScenario, ScenarioChange
from .common import (
    ErrorResponse,
    PositiveSI,
    ProjectScoped,
    TimeInterval,
    Timestamp,
    Versioned,
    WorldVersion,
)
from .evidence import Artifact, EvidenceReference
from .geometry import CalibrationMarker, MotionPlanningResult, Pose
from .world import Project, Relationship


class ProjectLookupResult(Versioned):
    project_id: UUID
    world_version: WorldVersion | None = None
    status: Literal["FOUND", "ERROR"]
    project: Project | None = None
    error: ErrorResponse | None = None


class ProjectToolInput(Versioned):
    project_id: UUID


class BuildTwinRequest(ProjectToolInput):
    artifact_ids: list[UUID] = Field(min_length=1)
    storey_global_id: str | None = None


class SnapshotToolInput(ProjectToolInput):
    world_version: WorldVersion


class QueryTwinRequest(SnapshotToolInput):
    effective_at: Timestamp
    entity_ids: list[UUID] = Field(default_factory=list)


class UpdateObservationRequest(SnapshotToolInput):
    artifact_id: UUID
    observed_at: Timestamp
    calibration_markers: list[CalibrationMarker] = Field(min_length=4)
    entity_hints: list[UUID] = Field(default_factory=list)


class MoveInRequest(SnapshotToolInput):
    equipment_id: UUID
    start: Pose
    target: Pose
    effective_at: Timestamp
    vertical_limit_m: PositiveSI | None = None


class AccessWindowsRequest(SnapshotToolInput):
    equipment_id: UUID
    horizon: TimeInterval
    duration_s: PositiveSI
    start: Pose
    target: Pose


class AnalysisToolRequest(SnapshotToolInput):
    entity_ids: list[UUID] = Field(default_factory=list)
    effective_at: Timestamp


class TraceRootCauseRequest(ProjectToolInput):
    finding_id: UUID


class AnalyzeImpactRequest(AnalysisToolRequest):
    scenario_id: UUID | None = None
    changes: list[ScenarioChange] = Field(default_factory=list)


class SimulateChangeRequest(ProjectToolInput):
    parent_version: WorldVersion
    changes: list[ScenarioChange] = Field(min_length=1)


class OptimizeRecoveryRequest(ProjectToolInput):
    scenario_id: UUID
    allowed_actions: list[str]
    objective: list[str] = Field(min_length=1)
    constraints: dict[str, JsonValue] = Field(default_factory=dict)


class GetEvidenceRequest(ProjectToolInput):
    reference_id: UUID
    kind: Literal["evidence", "proof"]


class GetJobStatusRequest(ProjectToolInput):
    job_id: UUID


class RootCauseTrace(ProjectScoped):
    finding_id: UUID
    event_ids: list[UUID]
    relationships: list[Relationship]
    evidence: list[EvidenceReference] = Field(min_length=1)
    limitations: list[str]


class ScenarioEvaluation(ProjectScoped):
    scenario: RecoveryScenario
    route_results: list[MotionPlanningResult]
    schedule_result: ImpactAnalysisResult | None = None
    limitations: list[str]


class EvidenceLookup(ProjectScoped):
    reference: EvidenceReference | None = None
    artifact: Artifact | None = None
    proof: DependencyProof | None = None
