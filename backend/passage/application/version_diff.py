"""Compare committed source records and trace candidate downstream effects."""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from json import dumps
from typing import Literal
from uuid import UUID

import networkx as nx
from pydantic import JsonValue

from passage.contracts.common import Contract, Timestamp, Versioned, WorldVersion
from passage.contracts.snapshot import ProjectSnapshot
from passage.intelligence.graph.projection import active

ChangeKind = Literal[
    "ENTITY",
    "FACT",
    "RELATIONSHIP",
    "ACTIVITY",
    "ORDER_LINE",
    "DELIVERY",
    "GEOMETRY",
    "GEOMETRY_ELEMENT",
    "OBSERVATION",
    "EQUIPMENT",
    "PLANNED_SITE_CHANGE",
    "MOVEMENT",
]
MAX_RESULTS = 100
MAX_VALUE_BYTES = 4096
MAX_EVIDENCE_IDS = 16
MAX_VISITS = 5000
MAX_DEPTH = 20


class ChangeSide(Contract):
    value: JsonValue = None
    evidence_ids: list[UUID]
    record_ids: list[UUID]
    truncated: bool


class SnapshotChange(Contract):
    kind: ChangeKind
    key: str
    operation: Literal["ADDED", "REMOVED", "MODIFIED", "RETIRED"]
    before: ChangeSide | None
    after: ChangeSide | None


class CausalStep(Contract):
    relationship_id: UUID
    type: Literal["PRECEDES", "REQUIRES"]
    from_id: UUID
    to_id: UUID
    evidence_ids: list[UUID]
    proof_id: UUID | None = None


class ImpactCandidate(Contract):
    activity_id: UUID
    seed_id: UUID
    path_world_version: WorldVersion
    path: list[CausalStep]


class VersionDiff(Versioned):
    project_id: UUID
    from_version: WorldVersion
    to_version: WorldVersion
    from_effective_at: Timestamp
    to_effective_at: Timestamp
    change_count: int
    changes: list[SnapshotChange]
    changes_truncated: bool
    impact_candidates: list[ImpactCandidate]
    impact_status: Literal["CANDIDATE_REACHABILITY"] = "CANDIDATE_REACHABILITY"
    impact_truncated: bool
    causal_cycle_detected: bool
    recomputation: Literal["FULL"] = "FULL"
    limitations: list[str]


def _canonical(value: JsonValue) -> str:
    return dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


@dataclass
class _Record:
    values: dict[str, JsonValue] = field(default_factory=dict)
    evidence_ids: set[UUID] = field(default_factory=set)
    record_ids: set[UUID] = field(default_factory=set)
    seeds: set[UUID] = field(default_factory=set)

    def side(self) -> ChangeSide:
        ordered = [self.values[key] for key in sorted(self.values)]
        value = ordered[0] if len(ordered) == 1 else ordered
        oversized = len(_canonical(value).encode("utf-8")) > MAX_VALUE_BYTES
        return ChangeSide(
            value=None if oversized else value,
            evidence_ids=sorted(self.evidence_ids)[:MAX_EVIDENCE_IDS],
            record_ids=sorted(self.record_ids)[:MAX_EVIDENCE_IDS],
            truncated=oversized
            or len(self.evidence_ids) > MAX_EVIDENCE_IDS
            or len(self.record_ids) > MAX_EVIDENCE_IDS,
        )


def _index(snapshot: ProjectSnapshot) -> dict[tuple[ChangeKind, str], _Record]:
    records: dict[tuple[ChangeKind, str], _Record] = defaultdict(_Record)

    def add(kind, key, source, *, exclude=(), evidence=(), seeds=(), record_id=None, fields=None):
        value = source.model_dump(
            mode="json",
            exclude={"project_id", "world_version", "schema_version", "evidence_ids", *exclude},
        )
        if fields:
            value.update(fields)
        if validity := value.get("validity"):
            validity.pop("recorded_at", None)
        record = records[kind, str(key)]
        record.values[_canonical(value)] = value
        record.evidence_ids.update(getattr(source, "evidence_ids", ()))
        record.evidence_ids.update(evidence)
        if record_id is not None:
            record.record_ids.add(record_id)
        record.seeds.update(seeds)

    for entity in snapshot.entities:
        aliases = {}
        for alias in entity.aliases:
            value = alias.model_dump(mode="json", exclude={"evidence_id"})
            aliases[_canonical(value)] = value
        add(
            "ENTITY",
            entity.entity_id,
            entity,
            exclude=("aliases",),
            evidence=(alias.evidence_id for alias in entity.aliases),
            fields={"aliases": [aliases[key] for key in sorted(aliases)]},
        )
    for fact in snapshot.facts:
        key = f"{fact.entity_id}:{fact.field}:{fact.layer}:{fact.validity.valid_from.isoformat()}"
        add("FACT", key, fact, exclude=("fact_id",), record_id=fact.fact_id)
    for relationship in snapshot.relationships:
        key = f"{relationship.type}:{relationship.source_id}:{relationship.target_id}:{relationship.origin}:{relationship.layer}"
        seeds = {endpoints[1]} if (endpoints := _causal_endpoints(relationship, snapshot)) else ()
        add(
            "RELATIONSHIP",
            key,
            relationship,
            exclude=("relationship_id", "proof_id"),
            seeds=seeds,
            record_id=relationship.relationship_id,
        )
    for activity in snapshot.activities:
        add("ACTIVITY", activity.activity_id, activity, seeds=[activity.activity_id])
    moves_by_asset = defaultdict(set)
    for movement in snapshot.movements:
        moves_by_asset[movement.equipment_id].add(movement.activity_id)
        add("MOVEMENT", movement.activity_id, movement, seeds=[movement.activity_id])
    orders = {line.order_line_id: line for line in snapshot.order_lines}
    for line in snapshot.order_lines:
        add(
            "ORDER_LINE",
            line.order_line_id,
            line,
            seeds=[line.equipment_id, *moves_by_asset[line.equipment_id]],
        )
    for delivery in snapshot.deliveries:
        line = orders.get(delivery.order_line_id)
        seeds = [line.equipment_id, *moves_by_asset[line.equipment_id]] if line else ()
        add("DELIVERY", delivery.event_id, delivery, seeds=seeds)
    for equipment in snapshot.equipment:
        add(
            "EQUIPMENT",
            equipment.entity_id,
            equipment,
            exclude=("envelope_version_id",),
            seeds=[equipment.entity_id, *moves_by_asset[equipment.entity_id]],
        )
    for planned in snapshot.planned_site_changes:
        add("PLANNED_SITE_CHANGE", planned.change_id, planned, seeds=[planned.activity_id])
    for observation in snapshot.observations:
        add(
            "OBSERVATION",
            observation.observation_id,
            observation,
            exclude=("evidence", "recorded_at"),
            evidence=(ref.evidence_id for ref in observation.evidence),
        )
    if geometry := snapshot.geometry:
        add(
            "GEOMETRY",
            "model",
            geometry,
            exclude=("elements", "geometry_version_id", "model_id", "model_artifact_id"),
            record_id=geometry.geometry_version_id,
            evidence=(ref for element in geometry.elements for ref in element.evidence_ids),
        )
        for element in geometry.elements:
            add(
                "GEOMETRY_ELEMENT",
                element.entity_id,
                element,
                exclude=("mesh_node_ids",),
                seeds=[element.entity_id, *moves_by_asset[element.entity_id]],
            )
    return records


def _causal_endpoints(edge, snapshot) -> tuple[UUID, UUID] | None:
    if (
        edge.type not in {"PRECEDES", "REQUIRES"}
        or edge.status not in {"RECORDED", "HUMAN_REVIEWED"}
        or edge.layer in {"INFERRED", "HYPOTHETICAL"}
        or not active(edge, snapshot)
    ):
        return None
    lag = edge.attributes.get("lag_s", 0)
    if (
        edge.attributes.get("dependency_type", "FS") != "FS"
        or isinstance(lag, bool)
        or not isinstance(lag, (int, float))
        or lag < 0
    ):
        return None
    if edge.type == "PRECEDES":
        return edge.source_id, edge.target_id
    return edge.target_id, edge.source_id


def _walk(snapshot, seeds, limit) -> tuple[list[ImpactCandidate], bool, bool]:
    entities = {
        entity.entity_id for entity in snapshot.entities if entity.lifecycle_status == "ACTIVE"
    }
    activity_ids = {item.activity_id for item in snapshot.activities} & entities
    graph = nx.DiGraph()
    for edge in sorted(snapshot.relationships, key=lambda item: item.relationship_id):
        endpoints = _causal_endpoints(edge, snapshot)
        if endpoints is None or not set(endpoints) <= entities or graph.has_edge(*endpoints):
            continue
        if edge.type == "PRECEDES" and not set(endpoints) <= activity_ids:
            continue
        graph.add_edge(*endpoints, relationship=edge)
    visited = seeds & entities
    pending = deque((seed, seed, ()) for seed in sorted(visited)[:MAX_VISITS])
    truncated = len(visited) > MAX_VISITS
    results = []
    while pending:
        current, root, path = pending.popleft()
        if current in activity_ids:
            if len(results) == limit:
                truncated = True
                break
            results.append(
                ImpactCandidate(
                    activity_id=current,
                    seed_id=root,
                    path_world_version=snapshot.world_version,
                    path=list(path),
                )
            )
        successors = sorted(graph.successors(current)) if current in graph else ()
        for target in successors:
            if target in visited:
                continue
            if len(path) == MAX_DEPTH or len(visited) >= MAX_VISITS:
                truncated = True
                continue
            edge = graph[current][target]["relationship"]
            step = CausalStep(
                relationship_id=edge.relationship_id,
                type=edge.type,
                from_id=current,
                to_id=target,
                evidence_ids=sorted(edge.evidence_ids)[:MAX_EVIDENCE_IDS],
                proof_id=edge.proof_id,
            )
            pending.append((target, root, (*path, step)))
            visited.add(target)
    return results, truncated, not nx.is_directed_acyclic_graph(graph)


def compare_versions(
    before: ProjectSnapshot, after: ProjectSnapshot, *, limit: int = MAX_RESULTS
) -> VersionDiff:
    if before.project_id != after.project_id or not 1 <= limit <= MAX_RESULTS:
        raise ValueError("Compare snapshots of one project with a supported result limit.")
    prior, current = _index(before), _index(after)
    changes = []
    seeds = set()
    change_count = 0
    for kind, key in sorted(prior.keys() | current.keys()):
        old, new = prior.get((kind, key)), current.get((kind, key))
        if old is not None and new is not None and old.values == new.values:
            continue
        change_count += 1
        for record in (old, new):
            if record:
                seeds.update(record.seeds)
        if len(changes) == limit:
            continue
        operation = "ADDED" if old is None else "REMOVED" if new is None else "MODIFIED"
        if (
            kind == "ENTITY"
            and old
            and new
            and any(value.get("lifecycle_status") == "RETIRED" for value in new.values.values())
            and any(value.get("lifecycle_status") == "ACTIVE" for value in old.values.values())
        ):
            operation = "RETIRED"
        changes.append(
            SnapshotChange(
                kind=kind,
                key=key,
                operation=operation,
                before=old.side() if old else None,
                after=new.side() if new else None,
            )
        )
    new_hits, new_truncated, new_cycle = _walk(after, seeds, limit)
    old_hits, old_truncated, old_cycle = _walk(before, seeds, limit)
    distinct = {item.activity_id: item for item in new_hits}
    for item in old_hits:
        distinct.setdefault(item.activity_id, item)
    return VersionDiff(
        project_id=before.project_id,
        from_version=before.world_version,
        to_version=after.world_version,
        from_effective_at=before.effective_at,
        to_effective_at=after.effective_at,
        change_count=change_count,
        changes=changes,
        changes_truncated=change_count > limit,
        impact_candidates=list(distinct.values())[:limit],
        impact_truncated=new_truncated or old_truncated or len(distinct) > limit,
        causal_cycle_detected=new_cycle or old_cycle,
        limitations=[
            "Reachability identifies candidate activities. Delay, slack and feasibility require full analysis.",
            "This comparison uses committed snapshots. Findings, proof validity and recoveries are available through analysis and scenario results.",
            "Generic property changes and contextual graph edges do not select downstream activities.",
        ],
    )
