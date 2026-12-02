"""Internal types exchanged with the bounded native IFC parser."""

from typing import Literal

from passage.contracts.common import Contract, Coordinate
from passage.contracts.world import RelationshipType


class IfcEntity(Contract):
    global_id: str
    step_id: int
    ifc_class: str
    name: str | None = None
    tag: str | None = None
    canonical_type: Literal[
        "PROJECT", "STOREY", "SPACE", "ASSET", "ELEMENT", "OPENING", "OBSTACLE", "SYSTEM"
    ]
    planning_role: (
        Literal["FLOOR", "OBSTACLE", "EQUIPMENT", "SPACE", "OPENING", "UNCLASSIFIED"] | None
    ) = None
    parent_global_ids: list[str] = []
    has_representation: bool | None = None


class IfcRelation(Contract):
    global_id: str
    source_global_id: str
    target_global_id: str
    ifc_class: str
    type: RelationshipType
    source_port_global_id: str | None = None
    target_port_global_id: str | None = None
    source_port_owner_global_ids: list[str] = []
    target_port_owner_global_ids: list[str] = []
    direction: Literal["SOURCE_TO_SINK", "UNSPECIFIED"] | None = None


class IfcProperty(Contract):
    entity_global_id: str
    definition_global_id: str
    relationship_global_id: str
    step_id: int
    set_name: str
    name: str
    value: bool | int | Coordinate | str
    source_unit: str | None = None
    value_m: Coordinate | None = None


class IfcPreflight(Contract):
    artifact_sha256: str
    schema_name: str
    project_global_id: str | None = None
    source_unit: str | None = None
    selected_storey_global_id: str | None = None
    storeys: list[IfcEntity] = []
    entities: list[IfcEntity] = []
    relations: list[IfcRelation] = []
    properties: list[IfcProperty] = []
    limitations: list[str] = []
    coverage_limitations: list[str] = []
    review_reasons: list[str] = []
