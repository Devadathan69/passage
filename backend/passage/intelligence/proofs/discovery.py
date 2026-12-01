"""Propose a finish-before-change dependency only after reproducible route and barrier checks."""

from datetime import timedelta
from time import perf_counter

import networkx as nx

from passage.contracts.analysis import (
    AlgorithmRun,
    DependencyDiscoveryInput,
    DependencyDiscoveryResult,
    DependencyProof,
    ProofSnapshot,
)
from passage.contracts.common import Validity
from passage.contracts.world import Relationship

from ..graph import schedule_graph
from ..spatial import plan_move
from ..spatial.state import motion_input, state_times
from ..support import identity, resolve, scope

RULE = "move-before-loss-of-access/1"


def invalidation_keys(snapshot, movement, change):
    # Full semantic fingerprint ensures that a changed obstacle or an alternative can invalidate a proof.
    items = {
        "geometry": snapshot.geometry,
        "move": movement,
        "equipment": snapshot.equipment,
        "site_changes": snapshot.planned_site_changes,
        "observations": snapshot.observations,
        "relationships": snapshot.relationships,
        "sources": snapshot.version.artifact_revisions,
        "change": change,
    }
    return [f"{key}/{identity(snapshot.project_id, value)}" for key, value in items.items()]


def revalidate_proof(proof, snapshot, movement, change):
    if proof.project_id != snapshot.project_id:
        raise ValueError("Cannot revalidate a foreign proof.")
    keys = invalidation_keys(snapshot, movement, change)
    if keys != proof.invalidation_keys:
        return proof.model_copy(update={"status": "STALE", "review_status": "REVIEW_REQUIRED"})
    return proof


def discover_dependencies(input: DependencyDiscoveryInput) -> DependencyDiscoveryResult:
    s = input.snapshot
    result = DependencyDiscoveryResult(**scope(s), status="COMPLETE")
    graph, issues = schedule_graph(s)
    result.review_reasons.extend(issues)
    if not s.movements or not s.geometry:
        result.review_reasons.append("Movement mapping and floor geometry are required.")
    for m in s.movements:
        if input.movement_activity_ids and m.activity_id not in input.movement_activity_ids:
            continue
        for c in s.planned_site_changes:
            if input.change_ids and c.change_id not in input.change_ids:
                continue
            if m.activity_id not in graph or c.activity_id not in graph:
                result.review_reasons.append(
                    "The movement and change must both map to scheduled activities."
                )
                continue
            if nx.has_path(graph, m.activity_id, c.activity_id):
                continue
            start_time = perf_counter()
            try:
                left = motion_input(s, m, c.effective_at - timedelta(microseconds=1))
                right = motion_input(s, m, c.effective_at)
            except ValueError as exc:
                result.review_reasons.append(str(exc))
                continue
            before, after = plan_move(left), plan_move(right)
            if after.status == "FEASIBLE_IN_MODEL":
                continue
            if before.status != "FEASIBLE_IN_MODEL" or after.status != "BLOCKED_IN_MODEL":
                result.review_reasons.append(
                    f"{c.change_id}: before {before.status}, after {after.status}."
                )
                continue

            def solids(manifest):
                return {
                    (e.entity_id, e.model_dump_json())
                    for e in manifest.elements
                    if e.planning_role in {"EQUIPMENT", "OBSTACLE", "FLOOR"}
                }

            changed = {uid for uid, _ in solids(left.geometry) ^ solids(right.geometry)}
            if (
                not changed
                or not changed.issubset(c.geometry_entity_ids)
                or not changed.intersection(after.blocking_geometry_ids)
            ):
                result.review_reasons.append(
                    "The barrier cannot be attributed to this change alone."
                )
                continue
            # A later reopening makes this a choice of windows, not a hard move-before-change edge.
            try:
                later = [
                    plan_move(motion_input(s, m, t)).status
                    for t in state_times(s)
                    if t > c.effective_at
                ]
            except ValueError as exc:
                result.review_reasons.append(str(exc))
                continue
            if "FEASIBLE_IN_MODEL" in later:
                continue
            if any(status != "BLOCKED_IN_MODEL" for status in later):
                result.review_reasons.append("A later modeled state has unresolved route coverage.")
                continue
            if nx.has_path(graph, c.activity_id, m.activity_id):
                result.review_reasons.append(
                    "The proposed move-before-change relation would close a cycle."
                )
                continue
            keys = invalidation_keys(s, m, c)
            rid = identity(s.project_id, RULE, m.activity_id, c.activity_id)
            pid = identity(s.project_id, rid, s.world_version, keys)
            ids = {e.evidence_id for e in before.evidence + after.evidence} | set(c.evidence_ids)
            refs = resolve([*before.evidence, *after.evidence, *s.evidence], ids)

            def point(data, output):
                return ProofSnapshot(
                    world_version=s.world_version,
                    effective_at=data.effective_at,
                    geometry_version_id=data.geometry.geometry_version_id,
                    outcome=output.status,
                    equipment_envelope_version_id=data.equipment.envelope_version_id,
                    poses=output.poses,
                )

            result.proofs.append(
                DependencyProof(
                    **scope(s),
                    proof_id=pid,
                    relationship_id=rid,
                    status="MODEL_VERIFIED",
                    review_status="REVIEW_REQUIRED",
                    rule=RULE,
                    rule_version="1",
                    before=point(left, before),
                    after=point(right, after),
                    blocking_geometry_ids=after.blocking_geometry_ids,
                    alternative_route_coverage=after.explored_domain,
                    evidence=refs,
                    conditional_constraint="Finish movement before this site change while the modeled barrier persists.",
                    assumptions=[
                        "Single-storey rectangular handling envelope and declared floor coverage."
                    ],
                    exclusions=after.limitations,
                    limitations=["A changed opening or alternate route requires a new check."],
                    confidence=after.confidence,
                    invalidation_keys=keys,
                    run=AlgorithmRun(
                        run_id=identity(s.project_id, pid, "check"),
                        algorithm=RULE,
                        algorithm_version=after.algorithm_version,
                        duration_ms=(perf_counter() - start_time) * 1000,
                    ),
                )
            )
            relation = Relationship(
                **scope(s),
                relationship_id=rid,
                source_id=m.activity_id,
                target_id=c.activity_id,
                type="PRECEDES",
                layer="INFERRED",
                status="INFERRED",
                review_status="REVIEW_REQUIRED",
                origin=RULE,
                validity=Validity(valid_from=s.effective_at, recorded_at=s.version.recorded_at),
                evidence_ids=[e.evidence_id for e in refs],
                proof_id=pid,
            )
            result.proposed_relationships.append(relation)
            graph.add_edge(m.activity_id, c.activity_id)
    if result.review_reasons or result.proofs:
        result.status = "REVIEW_REQUIRED"
    return result
