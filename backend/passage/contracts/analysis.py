"""Access, proof, anomaly, impact and counterfactual engine boundaries."""

from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from .common import (
    Confidence,
    Contract,
    NonEmpty,
    NonNegativeSI,
    PositiveSI,
    ProjectScoped,
    ResultStatus,
    ReviewStatus,
    TimeInterval,
    Timestamp,
    WorldVersion,
)
from .evidence import EvidenceReference
from .geometry import MotionOutcome, MotionPlanningResult, Pose
from .snapshot import ProjectSnapshot
from .world import Relationship


class GraphProjection(ProjectScoped):
    effective_at: Timestamp
    node_ids: list[UUID]
    relationships: list[Relationship]
    limitations: list[str] = Field(default_factory=list)


class SnapshotInput(ProjectScoped):
    snapshot: ProjectSnapshot

    @model_validator(mode="after")
    def check_snapshot(self) -> "SnapshotInput":
        if (self.snapshot.project_id, self.snapshot.world_version) != (
            self.project_id, self.world_version
        ):
            raise ValueError("The input and snapshot must use the same project and world version")
        return self


class AccessWindowInput(SnapshotInput):
    equipment_id: UUID
    horizon: TimeInterval
    duration_s: PositiveSI
    start: Pose
    target: Pose
    earliest_arrival: Timestamp | None = None
    prerequisites_ready_at: Timestamp | None = None


class FeasibleWindow(Contract):
    interval: TimeInterval
    earliest_start: Timestamp
    latest_start: Timestamp
    latest_finish: Timestamp
    path_artifact_id: UUID | None = None

    @model_validator(mode="after")
    def check_bounds(self) -> "FeasibleWindow":
        if not (
            self.interval.start <= self.earliest_start <= self.latest_start
            < self.latest_finish <= self.interval.end
        ):
            raise ValueError("Start and finish bounds must fit the feasible interval")
        return self


class AccessWindowResult(ProjectScoped):
    status: ResultStatus
    windows: list[FeasibleWindow] = Field(default_factory=list)
    blocking_event_ids: list[UUID] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class DependencyDiscoveryInput(SnapshotInput):
    movement_activity_ids: list[UUID] = Field(default_factory=list)
    change_ids: list[UUID] = Field(default_factory=list)


class AlgorithmRun(Contract):
    run_id: UUID
    algorithm: NonEmpty
    algorithm_version: NonEmpty
    duration_ms: NonNegativeSI | None = None
    trace_artifact_id: UUID | None = None


class ProofSnapshot(Contract):
    world_version: WorldVersion
    effective_at: Timestamp
    geometry_version_id: UUID
    equipment_envelope_version_id: UUID
    outcome: MotionOutcome
    path_artifact_id: UUID | None = None
    poses: list[Pose] = Field(default_factory=list)


class DependencyProof(ProjectScoped):
    proof_id: UUID
    relationship_id: UUID
    kind: Literal["SPATIAL", "TEMPORAL", "FUNCTIONAL", "PROCUREMENT"] = "SPATIAL"
    status: Literal["MODEL_VERIFIED", "CANDIDATE", "INCONCLUSIVE", "STALE", "REJECTED"]
    review_status: ReviewStatus
    rule: NonEmpty
    rule_version: NonEmpty
    before: ProofSnapshot | None = None
    after: ProofSnapshot | None = None
    conditional_constraint: NonEmpty
    blocking_geometry_ids: list[UUID] = Field(default_factory=list)
    alternative_route_coverage: NonEmpty | None = None
    evidence: list[EvidenceReference] = Field(min_length=1)
    assumptions: list[str]
    exclusions: list[str]
    limitations: list[str]
    confidence: Confidence
    run: AlgorithmRun
    invalidation_keys: list[NonEmpty] = Field(min_length=1)
    supersedes_proof_id: UUID | None = None
    human_approval_required: Literal[True] = True

    @model_validator(mode="after")
    def check_modeled_proof(self) -> "DependencyProof":
        if self.status == "MODEL_VERIFIED":
            if self.kind == "SPATIAL":
                if not (
                    self.before and self.before.outcome == "FEASIBLE_IN_MODEL"
                    and self.after and self.after.outcome == "BLOCKED_IN_MODEL"
                    and self.blocking_geometry_ids and self.alternative_route_coverage
                    and (self.before.poses or self.before.path_artifact_id or self.run.trace_artifact_id)
                ):
                    raise ValueError(
                        "A verified spatial proof requires before and after checks and a trace"
                    )
            elif self.run.trace_artifact_id is None:
                raise ValueError("A verified non-spatial proof requires a computation trace")
        return self


class DependencyDiscoveryResult(ProjectScoped):
    status: ResultStatus
    proposed_relationships: list[Relationship] = Field(default_factory=list)
    proofs: list[DependencyProof] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ConstraintCheckInput(SnapshotInput):
    entity_ids: list[UUID] = Field(default_factory=list)
    motion_results: list[MotionPlanningResult] = Field(default_factory=list)
    proofs: list[DependencyProof] = Field(default_factory=list)


class AnomalyFinding(ProjectScoped):
    finding_id: UUID
    category: Literal["SPATIAL", "TEMPORAL", "CONTEXT", "DEPENDENCY", "FUNCTIONAL",
                      "SPECIFICATION", "ALLOCATION", "OBSERVATION", "PROGRESS", "INVENTORY"]
    severity: Literal["INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL"]
    determination: Literal["VIOLATION_IN_MODEL", "CANDIDATE", "REVIEW_REQUIRED"]
    affected_ids: list[UUID] = Field(min_length=1)
    actual: JsonValue
    required: JsonValue
    summary: NonEmpty
    proposed_action: NonEmpty
    evidence: list[EvidenceReference] = Field(min_length=1)
    proof_ids: list[UUID] = Field(default_factory=list)
    review_status: ReviewStatus
    resolution_status: Literal["OPEN", "RESOLVED", "DISMISSED"]
    confidence: Confidence
    limitations: list[str]
    human_approval_required: Literal[True] = True


class ConstraintCheckResult(ProjectScoped):
    status: ResultStatus
    findings: list[AnomalyFinding] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ScenarioChange(Contract):
    entity_id: UUID
    kind: Literal["UPDATE_ETA", "RESCHEDULE_ACTIVITY", "CHANGE_GEOMETRY", "SELECT_ROUTE"]
    parameters: dict[str, JsonValue]
    evidence_ids: list[UUID] = Field(default_factory=list)


class ImpactAnalysisInput(SnapshotInput):
    changes: list[ScenarioChange] = Field(default_factory=list)
    proposed_relationships: list[Relationship] = Field(default_factory=list)


class ActivityImpact(Contract):
    activity_id: UUID
    baseline: TimeInterval | None = None
    projected: TimeInterval | None = None
    projected_start: Timestamp | None = None
    projected_finish: Timestamp | None = None
    finish_delta_s: int | None = None
    total_float_s: int | None = None
    propagation_relationship_ids: list[UUID] = Field(default_factory=list)


class ImpactAnalysisResult(ProjectScoped):
    status: Literal["FEASIBLE_IN_MODEL", "INFEASIBLE_IN_MODEL", "INCONCLUSIVE", "NOT_IMPLEMENTED"]
    affected_activities: list[ActivityImpact] = Field(default_factory=list)
    schedule: list[ActivityImpact] = Field(default_factory=list)
    potentially_affected_ids: list[UUID] = Field(default_factory=list)
    critical_path_ids: list[UUID] = Field(default_factory=list)
    milestone_effects: list[ActivityImpact] = Field(default_factory=list)
    unresolved_constraints: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)


class RecoveryScenario(ProjectScoped):
    scenario_id: UUID
    parent_version: WorldVersion
    layer: Literal["HYPOTHETICAL"] = "HYPOTHETICAL"
    changes: list[ScenarioChange] = Field(min_length=1)
    review_status: ReviewStatus
    human_approval_required: Literal[True] = True


class PermittedChange(Contract):
    entity_id: UUID
    kind: Literal["UPDATE_ETA", "RESCHEDULE_ACTIVITY"]
    window: TimeInterval
    evidence_ids: list[UUID] = Field(min_length=1)


class RecoveryInput(SnapshotInput):
    scenarios: list[RecoveryScenario] = Field(min_length=1)
    allowed_actions: list[NonEmpty]
    objective: list[NonEmpty] = Field(min_length=1)
    constraints: list[NonEmpty] = Field(default_factory=list)
    time_limit_s: PositiveSI | None = None
    permitted_windows: list[PermittedChange] = Field(default_factory=list)


class RecoveryCandidate(ProjectScoped):
    scenario_id: UUID
    status: Literal["MODEL_VERIFIED", "INFEASIBLE", "UNRESOLVED"]
    motion: MotionPlanningResult | None = None
    impact: ImpactAnalysisResult | None = None
    rank: int | None = Field(default=None, ge=1)
    estimated_intervention_cost: NonNegativeSI | None = None
    cost_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    unresolved_requirements: list[str] = Field(default_factory=list)
    required_approvals: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_rank(self) -> "RecoveryCandidate":
        if self.status == "MODEL_VERIFIED":
            if self.motion is None or self.motion.status != "FEASIBLE_IN_MODEL":
                raise ValueError("A verified recovery needs a verified motion result")
            if self.impact is None or self.impact.status != "FEASIBLE_IN_MODEL":
                raise ValueError("A verified recovery needs a feasible impact result")
        elif self.rank is not None:
            raise ValueError("Only verified candidates may be ranked")
        if (self.estimated_intervention_cost is None) != (self.cost_currency is None):
            raise ValueError("Cost and currency must be supplied together")
        return self


class RecoveryResult(ProjectScoped):
    verification_ids: list[UUID] = Field(default_factory=list)
    status: ResultStatus
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"] | None = None
    candidates: list[RecoveryCandidate] = Field(default_factory=list)
    objective: list[str] = Field(default_factory=list)
    time_limit_s: PositiveSI | None = None
    limitations: list[str] = Field(default_factory=list)


class RunMetrics(Contract):
    duration_ms: NonNegativeSI | None = None
    model_id: str | None = None
    estimated_model_cost_usd: NonNegativeSI | None = None


class AnalysisBundle(ProjectScoped):
    verification_ids: list[UUID] = Field(default_factory=list)
    run_id: UUID
    status: ResultStatus
    summary: NonEmpty
    confidence: Confidence | None = None
    evidence: list[EvidenceReference] = Field(default_factory=list)
    findings: list[UUID] = Field(default_factory=list)
    proof_ids: list[UUID] = Field(default_factory=list)
    limitations: list[str]
    human_approval_required: Literal[True] = True
    metrics: RunMetrics = Field(default_factory=RunMetrics)
    finding_records: list[AnomalyFinding] = Field(default_factory=list)
    discovery: DependencyDiscoveryResult | None = None
    impact: ImpactAnalysisResult | None = None

    @model_validator(mode="after")
    def check_evidence(self) -> "AnalysisBundle":
        if (self.findings or self.proof_ids) and not (self.evidence and self.confidence):
            raise ValueError("Findings and proofs require source evidence and confidence")
        return self
