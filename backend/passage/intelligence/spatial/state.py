"""Select an effective geometry state and bind a movement to source records."""

from collections import defaultdict

from passage.contracts.geometry import GeometryManifest, MotionPlanningInput
from passage.intelligence.support import identity, resolve, scope


def geometry_at(snapshot, at) -> GeometryManifest:
    if snapshot.geometry is None:
        raise ValueError("Missing versioned floor geometry.")
    manifest = snapshot.geometry
    timelines = defaultdict(list)
    roles = {e.entity_id: e.planning_role for e in manifest.elements}
    for change in sorted(snapshot.planned_site_changes, key=lambda c: c.effective_at):
        for uid in change.geometry_entity_ids:
            if uid not in roles:
                raise ValueError("A planned geometry change references an unmapped element.")
            if roles[uid] == "OPENING" and change.kind != "CHANGE_OPENING":
                continue  # The semantic void accompanies the changed solid.
            if change.kind == "CHANGE_OPENING":
                raise ValueError(
                    "A changed opening requires an explicitly modeled replacement solid."
                )
            if timelines[uid] and timelines[uid][-1].effective_at == change.effective_at:
                raise ValueError("Coincident geometry changes require review.")
            timelines[uid].append(change)

    elements = []
    for e in manifest.elements:
        if (e.valid_from and at < e.valid_from) or (e.valid_to and at >= e.valid_to):
            continue
        changes = timelines[e.entity_id]
        if changes:
            active = changes[0].kind == "REMOVE_OBSTACLE"
            for change in changes:
                if change.effective_at > at:
                    break
                active = change.kind != "REMOVE_OBSTACLE"
            if not active:
                continue
        elements.append(e)
    observed_times = set()
    for obs in sorted(snapshot.observations, key=lambda obs: obs.observed_at):
        if (
            obs.observed_at > at
            or obs.recorded_at > snapshot.version.recorded_at
            or obs.review_status != "APPROVED"
        ):
            continue
        if not obs.footprint or len(obs.entity_candidates) != 1:
            raise ValueError("Approved observation lacks an unambiguous footprint.")
        uid = obs.entity_candidates[0]
        if (uid, obs.observed_at) in observed_times:
            raise ValueError("Coincident approved observations of a solid require review.")
        observed_times.add((uid, obs.observed_at))
        previous = [e for e in elements if e.entity_id == uid and e.planning_role == "OBSTACLE"]
        if obs.observed_at < max(
            (c.effective_at for c in timelines[uid] if c.effective_at <= at),
            default=obs.observed_at,
        ):
            continue
        if len(previous) != 1:
            raise ValueError("Observed obstacle requires one mapped solid and vertical extent.")
        elements = [e for e in elements if e.entity_id != uid]
        elements.append(
            previous[0].model_copy(
                update={
                    "footprint": obs.footprint,
                    "holes": [],
                    "mesh_node_ids": [],
                    "state": "OBSERVED",
                    "evidence_ids": [e.evidence_id for e in obs.evidence],
                }
            )
        )
    version = identity(
        snapshot.project_id,
        manifest.geometry_version_id,
        [e.model_dump(mode="json") for e in elements],
    )
    return manifest.model_copy(update={"geometry_version_id": version, "elements": elements})


def motion_input(snapshot, movement, at, *, start=None, target=None):
    geometry = geometry_at(snapshot, at)
    floor = [
        e
        for e in geometry.elements
        if e.entity_id == movement.floor_id and e.planning_role == "FLOOR"
    ]
    specs = [e for e in snapshot.equipment if e.entity_id == movement.equipment_id]
    if len(floor) != 1 or len(specs) != 1:
        raise ValueError(
            "Movement requires one mapped floor and one unambiguous equipment envelope."
        )
    if any(
        e.planning_role == "FLOOR" and e.entity_id != movement.floor_id for e in geometry.elements
    ):
        raise ValueError("Multiple floor slabs require an explicit combined coverage domain.")
    reference_ids = [*movement.evidence_ids, *specs[0].evidence_ids]
    for e in geometry.elements:
        reference_ids.extend(e.evidence_ids)
    for change in snapshot.planned_site_changes:
        reference_ids.extend(change.evidence_ids)
    sources = resolve(
        [*snapshot.evidence, *(ref for obs in snapshot.observations for ref in obs.evidence)],
        reference_ids,
    )
    if set(reference_ids) != {e.evidence_id for e in sources}:
        raise ValueError("The snapshot is missing evidence for a modeled input.")
    return MotionPlanningInput(
        **scope(snapshot),
        geometry=geometry,
        equipment=specs[0].model_copy(update={"world_version": snapshot.world_version}),
        evidence=sources,
        effective_at=at,
        start=start or movement.start,
        target=target or movement.target,
        traversable_floor=floor[0].footprint,
        floor_holes=floor[0].holes,
        vertical_limit_m=movement.vertical_limit_m,
        uncertainty_margin_m=movement.uncertainty_margin_m,
        resolution_m=movement.resolution_m,
        rotation_step_rad=movement.rotation_step_rad,
        time_limit_s=movement.time_limit_s,
    )


def state_times(snapshot):
    candidates = [c.effective_at for c in snapshot.planned_site_changes]
    if snapshot.geometry:
        candidates.extend(
            t for e in snapshot.geometry.elements for t in (e.valid_from, e.valid_to) if t
        )
    candidates.extend(
        o.observed_at
        for o in snapshot.observations
        if o.review_status == "APPROVED" and o.recorded_at <= snapshot.version.recorded_at
    )
    return sorted(set(candidates))


def state_boundaries(snapshot, horizon):
    return [
        horizon.start,
        *(t for t in state_times(snapshot) if horizon.start < t < horizon.end),
        horizon.end,
    ]
