"""Effective-time NetworkX multigraph and normalized finish-to-start edges."""

import networkx as nx

from passage.contracts.analysis import GraphProjection
from passage.contracts.snapshot import ProjectSnapshot

from ..support import scope


def active(rel, snapshot):
    return (
        rel.review_status != "REJECTED"
        and rel.validity.recorded_at <= snapshot.version.recorded_at
        and rel.validity.valid_from <= snapshot.effective_at
        and (rel.validity.valid_to is None or snapshot.effective_at < rel.validity.valid_to)
    )


def build_graph(snapshot: ProjectSnapshot) -> GraphProjection:
    graph = nx.MultiDiGraph()
    graph.add_nodes_from(e.entity_id for e in snapshot.entities if e.lifecycle_status == "ACTIVE")
    limitations = []
    for r in snapshot.relationships:
        if not active(r, snapshot):
            continue
        if r.source_id not in graph or r.target_id not in graph:
            limitations.append(f"Relationship {r.relationship_id} lacks an active endpoint.")
            continue
        graph.add_edge(r.source_id, r.target_id, key=r.relationship_id, record=r)
    return GraphProjection(
        **scope(snapshot),
        effective_at=snapshot.effective_at,
        node_ids=list(graph),
        relationships=[r for *_, r in graph.edges(data="record")],
        limitations=limitations,
    )


def schedule_graph(snapshot, proposals=()):
    graph = nx.DiGraph()
    graph.add_nodes_from(a.activity_id for a in snapshot.activities)
    errors = []
    active_entities = {e.entity_id for e in snapshot.entities if e.lifecycle_status == "ACTIVE"}
    # The display graph omits dangling edges. Scheduling must still report a missing prerequisite.
    relationships = [
        r
        for r in snapshot.relationships
        if active(r, snapshot)
        and r.status in {"RECORDED", "HUMAN_REVIEWED"}
        and r.layer not in {"HYPOTHETICAL", "INFERRED"}
    ]
    for r in proposals:
        if (r.project_id, r.world_version) != (snapshot.project_id, snapshot.world_version):
            errors.append("Proposed edge belongs to a different project or version.")
        elif not active(r, snapshot):
            errors.append(f"Proposed edge {r.relationship_id} is inactive for this snapshot.")
        else:
            relationships.append(r)
    for r in relationships:
        if r.type not in {"PRECEDES", "REQUIRES"}:
            continue
        u, v = (r.target_id, r.source_id) if r.type == "REQUIRES" else (r.source_id, r.target_id)
        if u not in graph or v not in graph or u not in active_entities or v not in active_entities:
            if r.type == "PRECEDES":
                errors.append(f"Precedence {r.relationship_id} lacks an active scheduled endpoint.")
            elif v in graph:
                errors.append(f"Prerequisite {u} for activity {v} has no scheduled availability.")
            continue
        lag = r.attributes.get("lag_s", 0)
        if (
            isinstance(lag, bool)
            or not isinstance(lag, (int, float))
            or lag < 0
            or r.attributes.get("dependency_type", "FS") != "FS"
        ):
            errors.append(f"Unsupported lag or precedence type on {r.relationship_id}.")
            continue
        old = graph.get_edge_data(u, v) or {"ids": [], "lag": 0}
        graph.add_edge(u, v, ids=[*old["ids"], r.relationship_id], lag=max(old["lag"], lag))
    return graph, errors
