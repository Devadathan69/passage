"""Construction activities, planned geometry changes and procurement records."""

from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from .common import NonEmpty, NonNegativeSI, PositiveSI, ProjectScoped, TimeInterval, Timestamp


class ConstructionActivity(ProjectScoped):
    activity_id: UUID
    duration_s: NonNegativeSI
    calendar: NonEmpty
    baseline: TimeInterval | None = None
    planned: TimeInterval | None = None
    earliest_start: Timestamp | None = None
    latest_finish: Timestamp | None = None
    fixed_start: Timestamp | None = None
    fixed_finish: Timestamp | None = None
    evidence_ids: list[UUID] = Field(min_length=1)


class PlannedSiteChange(ProjectScoped):
    change_id: UUID
    activity_id: UUID
    effective_at: Timestamp
    kind: Literal["ADD_PARTITION", "REMOVE_OBSTACLE", "INSTALL_EQUIPMENT", "CHANGE_OPENING"]
    geometry_entity_ids: list[UUID] = Field(min_length=1)
    opening_before_m: PositiveSI | None = None
    opening_after_m: PositiveSI | None = None
    evidence_ids: list[UUID] = Field(min_length=1)


class PurchaseOrderLine(ProjectScoped):
    order_line_id: UUID
    order_reference: NonEmpty
    line_reference: NonEmpty
    equipment_id: UUID
    supplier: NonEmpty
    quantity: int = Field(gt=0)
    evidence_ids: list[UUID] = Field(min_length=1)


class DeliveryEvent(ProjectScoped):
    event_id: UUID
    order_line_id: UUID
    kind: Literal["ETA_ESTIMATED", "ETA_REVISED", "DELIVERED"]
    recorded_at: Timestamp
    expected_at: Timestamp | None = None
    expected_interval: TimeInterval | None = None
    delivered_at: Timestamp | None = None
    evidence_ids: list[UUID] = Field(min_length=1)

    @model_validator(mode="after")
    def check_delivery_state(self) -> "DeliveryEvent":
        if self.kind == "DELIVERED":
            if self.delivered_at is None:
                raise ValueError("A delivered event requires an actual delivery timestamp")
        elif self.delivered_at is not None or not (self.expected_at or self.expected_interval):
            raise ValueError("An ETA event requires an estimate and carries no actual delivery")
        return self
