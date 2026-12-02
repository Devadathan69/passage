"""Filter a point-in-time snapshot for a canonical entity query."""

from uuid import UUID

from passage.application.workflow import invalid
from passage.contracts.snapshot import ProjectSnapshot


def scoped_snapshot(snapshot: ProjectSnapshot, entity_ids: list[UUID]) -> ProjectSnapshot:
    selected = set(entity_ids)
    if not selected:
        return snapshot
    entities = [item for item in snapshot.entities if item.entity_id in selected]
    if {item.entity_id for item in entities} != selected:
        raise invalid("All selected entities must belong to the requested world version.", snapshot.project_id)

    order_lines = [
        item for item in snapshot.order_lines
        if item.order_line_id in selected or item.equipment_id in selected
    ]
    line_ids = {item.order_line_id for item in order_lines}
    records = {
        "facts": [item for item in snapshot.facts if item.entity_id in selected],
        "relationships": [
            item for item in snapshot.relationships if {item.source_id, item.target_id} <= selected
        ],
        "equipment": [item for item in snapshot.equipment if item.entity_id in selected],
        "activities": [item for item in snapshot.activities if item.activity_id in selected],
        "order_lines": order_lines,
        "deliveries": [item for item in snapshot.deliveries if item.order_line_id in line_ids],
        "planned_site_changes": [
            item for item in snapshot.planned_site_changes if set(item.geometry_entity_ids) <= selected
        ],
        "movements": [
            item for item in snapshot.movements
            if {item.activity_id, item.equipment_id, item.floor_id} <= selected
        ],
    }
    geometry = snapshot.geometry
    elements = [item for item in geometry.elements if item.entity_id in selected] if geometry else []
    observations = [
        item for item in snapshot.observations
        if item.entity_candidates and set(item.entity_candidates) <= selected
    ]
    scoped_evidence = {alias.evidence_id for item in entities for alias in item.aliases}
    scoped_evidence.update(
        evidence_id
        for group in [*records.values(), elements]
        for item in group
        for evidence_id in item.evidence_ids
    )
    scoped_evidence.update(ref.evidence_id for item in observations for ref in item.evidence)
    events = [item for item in snapshot.events if set(item.evidence_ids).intersection(scoped_evidence)]
    scoped_evidence.update(key for item in events for key in item.evidence_ids)
    evidence = [item for item in snapshot.evidence if item.evidence_id in scoped_evidence]
    artifacts = {item.artifact_id for item in evidence}
    return snapshot.model_copy(update={
        **records, "entities": entities, "observations": observations,
        "geometry": geometry.model_copy(update={
            "elements": elements, "coverage_complete": False, "model_artifact_id": None,
        }) if geometry else None,
        "events": events, "evidence": evidence,
        "artifacts": [item for item in snapshot.artifacts if item.artifact_id in artifacts],
    })
