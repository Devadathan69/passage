"""Project metadata, canonical identities, facts and temporal relationships."""

from typing import Literal
from uuid import UUID

from pydantic import Field, JsonValue, model_validator

from .common import (
    Contract,
    FactStatus,
    NonEmpty,
    Point3,
    ProjectScoped,
    ReviewStatus,
    Timestamp,
    Timezone,
    Validity,
    Versioned,
    WorldLayer,
    WorldVersion,
)
from .evidence import Artifact, EvidenceReference


class ReviewDecisionRequest(Versioned):
    target_id: UUID
    target_type: Literal["OBSERVATION", "MATCH", "DEPENDENCY"]
    expected_version: WorldVersion
    decision: Literal["APPROVED", "REJECTED"]
    reason: NonEmpty = Field(max_length=2000)


class ReviewDecisionResult(ProjectScoped):
    target_id: UUID
    decision: Literal["APPROVED", "REJECTED"]
    event_id: UUID


class ProjectCreate(Versioned):
    name: NonEmpty = Field(max_length=120)
    timezone: Timezone = "Asia/Kolkata"
    origin: Point3 = (0, 0, 0)
    synthetic: bool = True


class Project(ProjectScoped):
    name: NonEmpty
    timezone: Timezone
    model_unit: Literal["m"] = "m"
    origin: Point3
    synthetic: bool
    created_at: Timestamp


class ProjectList(Versioned):
    projects: list[Project]
    next_offset: int | None = None


class EntityAlias(Contract):
    external_system: NonEmpty
    external_id: NonEmpty
    evidence_id: UUID
    resolution_status: Literal["CANDIDATE", "EXACT_MATCH", "HUMAN_REVIEWED", "REJECTED"]


class CanonicalEntity(ProjectScoped):
    entity_id: UUID
    type: Literal[
        "PROJECT", "STOREY", "SPACE", "ELEMENT", "OPENING", "OBSTACLE", "ASSET",
        "ORDER_LINE", "DELIVERY", "ACTIVITY", "MILESTONE", "SYSTEM", "REQUIREMENT",
        "DOCUMENT", "OBSERVATION", "EVENT", "PROOF", "FINDING", "SCENARIO",
    ]
    canonical_tag: NonEmpty
    display_name: NonEmpty
    lifecycle_status: Literal["ACTIVE", "RETIRED"]
    aliases: list[EntityAlias] = Field(default_factory=list)


class Fact(ProjectScoped):
    fact_id: UUID
    entity_id: UUID
    field: NonEmpty
    value: JsonValue
    raw_value: JsonValue = None
    source_unit: str | None = None
    normalized_si_value: JsonValue = None
    si_unit: str | None = None
    layer: WorldLayer
    status: FactStatus
    review_status: ReviewStatus
    validity: Validity
    evidence_ids: list[UUID] = Field(min_length=1)

    @model_validator(mode="after")
    def check_review(self) -> "Fact":
        if self.status == "HUMAN_REVIEWED" and self.review_status != "APPROVED":
            raise ValueError("A human-reviewed fact must have an approved review")
        return self


RelationshipType = Literal[
    "LOCATED_IN", "PART_OF", "HAS_OPENING", "ORDERED_AS", "EXPECTED_BY", "ASSIGNED_TO",
    "PRODUCES_STATE", "PRECEDES", "REQUIRES", "CONNECTS_TO", "OBSERVED_AS",
    "SUPPORTED_BY", "CONTRADICTS", "DERIVED_FROM", "INVALIDATES",
]


class Relationship(ProjectScoped):
    relationship_id: UUID
    source_id: UUID
    target_id: UUID
    type: RelationshipType
    layer: WorldLayer
    status: FactStatus
    review_status: ReviewStatus
    origin: NonEmpty
    validity: Validity
    attributes: dict[str, JsonValue] = Field(default_factory=dict)
    evidence_ids: list[UUID] = Field(default_factory=list)
    proof_id: UUID | None = None

    @model_validator(mode="after")
    def check_provenance(self) -> "Relationship":
        if not self.evidence_ids and self.proof_id is None:
            raise ValueError("A relationship needs evidence or a proof reference")
        if self.status == "HUMAN_REVIEWED" and self.review_status != "APPROVED":
            raise ValueError("A human-reviewed relationship must have an approved review")
        return self


class ProjectEvent(ProjectScoped):
    event_id: UUID
    sequence: int = Field(ge=1)
    kind: NonEmpty
    effective_at: Timestamp
    recorded_at: Timestamp
    source: NonEmpty
    layer: WorldLayer
    evidence_ids: list[UUID] = Field(default_factory=list)
    payload: dict[str, JsonValue]
    idempotency_key: NonEmpty


class WorldVersionRecord(ProjectScoped):
    recorded_at: Timestamp
    parent_version: WorldVersion | None = None
    event_ids: list[UUID] = Field(default_factory=list)
    artifact_revisions: dict[UUID, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_parent(self) -> "WorldVersionRecord":
        if self.parent_version is not None and self.parent_version >= self.world_version:
            raise ValueError("The parent must precede its world version")
        return self


class SnapshotSourceRecords(Contract):
    entities: list[CanonicalEntity] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    relationships: list[Relationship] = Field(default_factory=list)
    evidence: list[EvidenceReference] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
    events: list[ProjectEvent] = Field(default_factory=list)
