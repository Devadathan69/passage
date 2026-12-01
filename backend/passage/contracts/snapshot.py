"""Versioned materialization of the five logical twin views."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .common import ProjectScoped, Timestamp, Versioned
from .evidence import Artifact, EvidenceReference
from .geometry import (
    EquipmentSpecification,
    GeometryManifest,
    MovementDefinition,
    ObservationProposal,
)
from .schedule import ConstructionActivity, DeliveryEvent, PlannedSiteChange, PurchaseOrderLine
from .world import Project, SnapshotSourceRecords, WorldVersionRecord


class ProjectSnapshot(ProjectScoped, SnapshotSourceRecords):
    project: Project
    version: WorldVersionRecord
    effective_at: Timestamp
    geometry: GeometryManifest | None = None
    equipment: list[EquipmentSpecification] = Field(default_factory=list)
    activities: list[ConstructionActivity] = Field(default_factory=list)
    order_lines: list[PurchaseOrderLine] = Field(default_factory=list)
    deliveries: list[DeliveryEvent] = Field(default_factory=list)
    planned_site_changes: list[PlannedSiteChange] = Field(default_factory=list)
    observations: list[ObservationProposal] = Field(default_factory=list)
    movements: list[MovementDefinition] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_scope(self) -> "ProjectSnapshot":
        for record in (self.project, self.version, self.geometry):
            if record is not None and (record.project_id, record.world_version) != (
                self.project_id, self.world_version
            ):
                raise ValueError("Snapshot metadata and geometry must match its project and version")
        groups = (
            self.entities, self.facts, self.relationships, self.evidence, self.artifacts, self.events,
            self.equipment, self.activities, self.order_lines, self.deliveries,
            self.planned_site_changes, self.observations,
        )
        if any(
            record.project_id != self.project_id or record.world_version > self.world_version
            for records in groups
            for record in records
        ):
            raise ValueError("A snapshot cannot include foreign or future world records")
        return self


class AnalysisScope(ProjectScoped):
    effective_at: Timestamp
    entity_ids: list[UUID] = Field(default_factory=list)
    scenario_id: UUID | None = None


class AtlasFixture(Versioned):
    fixture_id: Literal["PROJECT-ATLAS"] = "PROJECT-ATLAS"
    synthetic: Literal[True] = True
    snapshot: ProjectSnapshot
    incoming_artifacts: list[Artifact]
    incoming_evidence: list[EvidenceReference]
    incoming_delivery_events: list[DeliveryEvent]
