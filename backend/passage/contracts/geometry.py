"""Geometry, calibrated capture and motion planning contracts."""

from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from .common import (
    Confidence,
    Contract,
    Coordinate,
    NonEmpty,
    NonNegativeSI,
    Point2,
    Point3,
    PositiveSI,
    ProjectScoped,
    ResultStatus,
    ReviewStatus,
    Timestamp,
    WorldLayer,
)
from .evidence import Artifact, EvidenceReference

Ring = Annotated[list[Point2], Field(min_length=3)]
MatrixRow = tuple[Coordinate, Coordinate, Coordinate, Coordinate]
Matrix4 = tuple[MatrixRow, MatrixRow, MatrixRow, MatrixRow]
VertexIndex = Annotated[int, Field(ge=0)]


class MeshElement(Contract):
    entity_id: UUID
    planning_role: Literal["FLOOR", "OBSTACLE", "EQUIPMENT", "SPACE", "OPENING", "UNCLASSIFIED"] = "UNCLASSIFIED"
    ifc_global_id: NonEmpty | None = None
    mesh_node_ids: list[NonEmpty] = Field(default_factory=list)
    footprint: Ring
    holes: list[Ring] = Field(default_factory=list)
    source_placement: Matrix4 | None = None
    z_min: Coordinate
    z_max: Coordinate
    state: WorldLayer
    valid_from: Timestamp | None = None
    valid_to: Timestamp | None = None
    evidence_ids: list[UUID] = Field(min_length=1)

    @model_validator(mode="after")
    def check_bounds(self) -> "MeshElement":
        if self.z_max < self.z_min:
            raise ValueError("z_max must be at or above z_min")
        if self.valid_from and self.valid_to and self.valid_to <= self.valid_from:
            raise ValueError("valid_to must follow valid_from")
        return self


class GeometryManifest(ProjectScoped):
    model_id: UUID
    geometry_version_id: UUID
    units: Literal["m"] = "m"
    axis_convention: Literal["XYZ_Z_UP"] = "XYZ_Z_UP"
    render_transform: Literal["x,z,-y"] = "x,z,-y"
    local_origin: Point3
    source_unit: NonEmpty | None = None
    model_to_world: Matrix4 | None = None
    model_artifact_id: UUID | None = None
    elements: list[MeshElement]
    coverage_complete: bool = False


class TriangleMesh(Contract):
    node_id: NonEmpty
    entity_id: UUID
    vertices_m: list[Point3] = Field(min_length=3)
    triangles: list[tuple[VertexIndex, VertexIndex, VertexIndex]] = Field(min_length=1)

    @model_validator(mode="after")
    def check_indices(self) -> "TriangleMesh":
        if any(index >= len(self.vertices_m) for face in self.triangles for index in face):
            raise ValueError("Mesh triangle references a vertex outside the position buffer")
        return self


class IfcImportInput(ProjectScoped):
    artifact: Artifact
    source_path: Path
    storey_global_id: NonEmpty | None = None
    local_origin: Point3 | None = None
    entity_bindings: dict[str, UUID] = Field(default_factory=dict)
    declared_complete_storey: bool = False

    @model_validator(mode="after")
    def check_ifc(self) -> "IfcImportInput":
        if self.artifact.project_id != self.project_id or self.artifact.kind != "IFC":
            raise ValueError("The import requires an IFC artifact from this project")
        return self


class GeometryImportResult(ProjectScoped):
    status: ResultStatus
    manifest: GeometryManifest | None = None
    meshes: list[TriangleMesh] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)


class CalibrationMarker(Contract):
    marker_id: int = Field(ge=0)
    world_corners_m: tuple[Point2, Point2, Point2, Point2]


class ObstacleMarker(Contract):
    marker_id: int = Field(ge=0)
    entity_id: UUID
    length_m: PositiveSI
    width_m: PositiveSI


class CaptureInput(ProjectScoped):
    artifact: Artifact
    source_path: Path
    observed_at: Timestamp
    calibration_markers: list[CalibrationMarker] = Field(min_length=4)
    entity_hints: list[UUID] = Field(default_factory=list)
    obstacle_marker: ObstacleMarker | None = None
    maximum_residual_px: PositiveSI = 2.0
    maximum_age_s: PositiveSI | None = None

    @model_validator(mode="after")
    def check_capture(self) -> "CaptureInput":
        if self.artifact.project_id != self.project_id or self.artifact.kind != "PHOTO":
            raise ValueError("The capture requires a photo artifact from this project")
        if len({marker.marker_id for marker in self.calibration_markers}) != len(
            self.calibration_markers
        ):
            raise ValueError("Calibration markers must have distinct IDs")
        return self


class ObservationProposal(ProjectScoped):
    observation_id: UUID
    artifact_id: UUID
    source_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    observed_at: Timestamp
    recorded_at: Timestamp
    entity_candidates: list[UUID]
    footprint: Ring | None = None
    reprojection_error_px: NonNegativeSI | None = None
    homography: tuple[Point3, Point3, Point3] | None = None
    image_footprint_px: list[Point2] = Field(default_factory=list)
    review_status: ReviewStatus
    confidence: Confidence | None = None
    evidence: list[EvidenceReference] = Field(min_length=1)
    limitations: list[str] = Field(default_factory=list)


class EquipmentSpecification(ProjectScoped):
    entity_id: UUID
    envelope_version_id: UUID
    length_m: PositiveSI
    width_m: PositiveSI
    height_m: PositiveSI
    lateral_clearance_m: NonNegativeSI
    evidence_ids: list[UUID] = Field(min_length=1)


class Pose(Contract):
    x_m: Coordinate
    y_m: Coordinate
    theta_rad: Coordinate


class MovementDefinition(Contract):
    activity_id: UUID
    equipment_id: UUID
    floor_id: UUID
    start: Pose
    target: Pose
    vertical_limit_m: PositiveSI | None = None
    resolution_m: PositiveSI = 0.20
    rotation_step_rad: PositiveSI = 0.2617993877991494
    uncertainty_margin_m: NonNegativeSI = 0
    time_limit_s: PositiveSI = 4
    evidence_ids: list[UUID] = Field(min_length=1)


class MotionPlanningInput(ProjectScoped):
    equipment: EquipmentSpecification
    geometry: GeometryManifest
    effective_at: Timestamp
    start: Pose
    target: Pose
    traversable_floor: Ring
    floor_holes: list[Ring] = Field(default_factory=list)
    vertical_limit_m: PositiveSI | None = None
    uncertainty_margin_m: NonNegativeSI = 0
    resolution_m: PositiveSI
    rotation_step_rad: PositiveSI
    time_limit_s: PositiveSI
    evidence: list[EvidenceReference] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_scope(self) -> "MotionPlanningInput":
        if any(
            (record.project_id, record.world_version) != (self.project_id, self.world_version)
            for record in (self.equipment, self.geometry)
        ):
            raise ValueError("The planner inputs must use the same project and world version")
        return self


MotionOutcome = Literal[
    "FEASIBLE_IN_MODEL", "BLOCKED_IN_MODEL", "NO_PATH_FOUND", "INCONCLUSIVE", "NOT_IMPLEMENTED",
]


class MotionPlanningResult(ProjectScoped):
    status: MotionOutcome
    equipment_id: UUID | None = None
    effective_at: Timestamp | None = None
    algorithm_version: NonEmpty
    poses: list[Pose] = Field(default_factory=list)
    path_artifact_id: UUID | None = None
    blocking_geometry_ids: list[UUID] = Field(default_factory=list)
    minimum_clearance_m: NonNegativeSI | None = None
    resolution_m: PositiveSI | None = None
    rotation_step_rad: PositiveSI | None = None
    validation_tolerance_m: NonNegativeSI | None = None
    uncertainty_margin_m: NonNegativeSI | None = None
    explored_domain: str | None = None
    evidence: list[EvidenceReference] = Field(default_factory=list)
    confidence: Confidence | None = None
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    human_approval_required: Literal[True] = True

    @model_validator(mode="after")
    def check_outcome(self) -> "MotionPlanningResult":
        if self.status == "FEASIBLE_IN_MODEL" and not (
            self.evidence and (self.poses or self.path_artifact_id)
        ):
            raise ValueError("A modeled feasible route requires a trajectory and evidence")
        if self.status == "BLOCKED_IN_MODEL" and not (self.evidence and self.explored_domain):
            raise ValueError("A modeled blocker requires evidence and a stated coverage domain")
        if self.status in ("FEASIBLE_IN_MODEL", "BLOCKED_IN_MODEL") and self.confidence is None:
            raise ValueError("A modeled determination requires evidence confidence")
        return self
