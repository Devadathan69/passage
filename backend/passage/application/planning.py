"""Materialize source-backed planning inputs as a new project version."""

from uuid import UUID, uuid5

from passage.contracts.schedule import PlannedSiteChange
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import ProjectEvent

from .commands import PlanningContextCommand
from .workflow import advance, invalid, with_event


def apply_planning_context(
    snapshot: ProjectSnapshot, command: PlanningContextCommand, job_id: UUID,
) -> tuple[ProjectSnapshot, ProjectEvent]:
    if snapshot.geometry is None:
        raise invalid("Import the planning floor first.", snapshot.project_id)

    activity_ids = {item.activity_id for item in snapshot.activities}
    available_evidence = {item.evidence_id for item in snapshot.evidence}
    geometry = {item.entity_id: item.planning_role for item in snapshot.geometry.elements}
    evidence_ids: set[UUID] = set()
    target = advance(snapshot)
    movement = command.movement
    if movement:
        specs = [item for item in snapshot.equipment if item.entity_id == movement.equipment_id]
        if (
            movement.activity_id not in activity_ids
            or geometry.get(movement.floor_id) != "FLOOR"
            or len(specs) != 1
        ):
            raise invalid("Choose an imported activity, floor and equipment envelope.", snapshot.project_id)
        evidence_ids.update(movement.evidence_ids)
        target.movements = [
            entry for entry in snapshot.movements
            if entry.equipment_id != movement.equipment_id
        ] + [movement]

    occupied_times = {
        (entity_id, change.effective_at)
        for change in snapshot.planned_site_changes for entity_id in change.geometry_entity_ids
    }
    changes = []
    for index, change in enumerate(command.site_changes):
        allowed_roles = {"EQUIPMENT", "OBSTACLE"} if change.kind == "INSTALL_EQUIPMENT" else {"OBSTACLE"}
        times = {(entity_id, change.effective_at) for entity_id in change.geometry_entity_ids}
        if (
            change.activity_id not in activity_ids
            or any(geometry.get(entity_id) not in allowed_roles for entity_id in change.geometry_entity_ids)
            or len(times) != len(change.geometry_entity_ids)
            or times & occupied_times
        ):
            raise invalid("Choose a mapped solid and activity without a coincident change.", snapshot.project_id)
        occupied_times.update(times)
        evidence_ids.update(change.evidence_ids)
        changes.append(PlannedSiteChange(
            project_id=snapshot.project_id, world_version=target.world_version,
            change_id=uuid5(job_id, str(index)),
            **change.model_dump(exclude={"schema_version"}),
        ))
    if evidence_ids - available_evidence:
        raise invalid("Planning input evidence must belong to the selected world version.", snapshot.project_id)
    target.planned_site_changes = [*snapshot.planned_site_changes, *changes]
    return with_event(
        target, kind="PLANNING_CONTEXT_SET", key=f"planning:{job_id}",
        evidence_ids=sorted(evidence_ids), source="Confirmed project planning inputs",
        payload=command.model_dump(mode="json", exclude={"idempotency_key"}),
    )
