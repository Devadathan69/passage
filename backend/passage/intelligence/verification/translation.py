"""Normalize the deterministic engine's inputs separately from its candidate assignments."""

from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

import networkx as nx

from passage.contracts.analysis import (
    AnalysisBundle,
    DependencyDiscoveryInput,
    DependencyDiscoveryResult,
    RecoveryInput,
    RecoveryResult,
)
from passage.contracts.snapshot import ProjectSnapshot
from passage.intelligence.graph import schedule_graph
from passage.intelligence.temporal import arrival_for, changed_snapshot
from passage.intelligence.temporal.scheduling import ASSUMPTIONS, DATE

from .protocol import VerificationRequest, digest, make_request

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
MODEL_ASSUMPTIONS = [
    *ASSUMPTIONS,
    "Source dates, identities, equipment availability and durations are supplied inputs.",
    "Access windows come from the modeled geometry, floor coverage and route computation.",
    "Resource capacity, working shifts and physical construction safety are outside this model.",
]


def timestamp(value: datetime) -> int:
    delta = value - EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def duration(seconds: float) -> int:
    ticks = Decimal(str(seconds)) * 1_000_000
    if not ticks.is_finite() or ticks < 0 or ticks != ticks.to_integral_value():
        raise ValueError("A duration or lag cannot be represented exactly in microseconds.")
    return int(ticks)


def _activity(
    uid, ticks, releases=(), fixed_starts=(), fixed_finishes=(), deadlines=(), windows=None
):
    return {
        "id": str(uid),
        "duration": ticks,
        "releases": sorted(set(releases)),
        "fixedStarts": sorted(set(fixed_starts)),
        "fixedFinishes": sorted(set(fixed_finishes)),
        "deadlines": sorted(set(deadlines)),
        "windows": windows,
    }


def normalize(snapshot, proposals):
    """Only relations accepted by the existing effective-time projection enter the model."""
    graph, issues = schedule_graph(snapshot, proposals)
    activities = []
    ids = {a.activity_id for a in snapshot.activities}
    if len(ids) != len(snapshot.activities):
        issues.append("Activity identities are duplicated.")
    if not ids:
        issues.append("No activities are available for a schedule certificate.")
    releases = {uid: [] for uid in ids}
    fixed = {uid: [] for uid in ids}
    evidence = set()
    for change in snapshot.planned_site_changes:
        if change.activity_id not in ids:
            issues.append("A geometry event references an unknown activity.")
            continue
        fixed[change.activity_id].append(timestamp(change.effective_at))
        evidence.update(change.evidence_ids)
    for move in snapshot.movements:
        at = arrival_for(snapshot, move.equipment_id)
        if at is None or move.activity_id not in ids:
            issues.append(
                "A movement lacks a scheduled identity or unambiguous equipment availability."
            )
            continue
        releases[move.activity_id].append(timestamp(at))
        evidence.update(move.evidence_ids)
        order_ids = {
            o.order_line_id for o in snapshot.order_lines if o.equipment_id == move.equipment_id
        }
        for item in [*snapshot.order_lines, *snapshot.deliveries]:
            if (
                item.order_line_id in order_ids
                and getattr(item, "recorded_at", snapshot.version.recorded_at)
                <= snapshot.version.recorded_at
            ):
                evidence.update(item.evidence_ids)
    for a in snapshot.activities:
        if a.calendar != "CONTINUOUS_DAY":
            issues.append(f"Unsupported calendar for {a.activity_id}.")
        evidence.update(a.evidence_ids)
        start = a.planned or a.baseline
        releases[a.activity_id].extend(
            timestamp(t) for t in (a.earliest_start, start.start if start else None) if t
        )
        fixed[a.activity_id].extend(timestamp(t) for t in (a.fixed_start,) if t)
        activities.append(
            _activity(
                a.activity_id,
                duration(a.duration_s),
                releases[a.activity_id],
                fixed[a.activity_id],
                [timestamp(a.fixed_finish)] if a.fixed_finish else [],
                [timestamp(a.latest_finish)] if a.latest_finish else [],
            )
        )
    accepted = {uid for _, _, data in graph.edges(data=True) for uid in data["ids"]}
    edges = []
    seen = set()
    for r in [*snapshot.relationships, *proposals]:
        if r.relationship_id not in accepted:
            continue
        if r.relationship_id in seen:
            issues.append("A scheduled relationship identifier is duplicated.")
            continue
        seen.add(r.relationship_id)
        if set(r.attributes) - {"dependency_type", "lag_s"}:
            issues.append(f"Unrecognized scheduling attributes on {r.relationship_id}.")
        evidence.update(r.evidence_ids)
        edges.append(
            {
                "source": str(r.source_id),
                "target": str(r.target_id),
                "kind": r.type,
                "lag": duration(r.attributes.get("lag_s", 0)),
            }
        )
    # Vertex witnesses use the first matching edge. Put the strongest parallel constraint
    # first, preserving every original typed relation and its source direction.
    edges.sort(key=lambda edge: -edge["lag"])
    if evidence - {e.evidence_id for e in snapshot.evidence}:
        issues.append("Schedule references unresolved source evidence.")
    return {"activities": activities, "edges": edges}, sorted(evidence), list(dict.fromkeys(issues))


def _windows_for_schedule(snapshot, impact, instance, evidence):
    from passage.intelligence.spatial import plan_move
    from passage.intelligence.spatial.state import motion_input, state_times

    schedule = {a.activity_id: a for a in impact.schedule}
    activities = {a["id"]: a for a in instance["activities"]}
    boundaries = state_times(snapshot)
    for move in snapshot.movements:
        assignment = schedule.get(move.activity_id)
        if assignment is None or not assignment.projected_start or not assignment.projected_finish:
            raise ValueError("Movement has no complete projected interval.")
        at, end = assignment.projected_start, assignment.projected_finish
        if end <= at or any(at < t < end for t in boundaries):
            raise ValueError(
                "Movement spans multiple modeled geometry states or has zero duration."
            )
        # Geometry is an explicit premise. Recheck the branch's own floor and movement.
        motion = plan_move(motion_input(snapshot, move, at))
        if motion.status != "FEASIBLE_IN_MODEL":
            raise ValueError(f"Access at the scheduled time is unresolved ({motion.status}).")
        evidence.update(e.evidence_id for e in motion.evidence)
        lo = max((t for t in boundaries if t <= at), default=datetime.min.replace(tzinfo=UTC))
        hi = min((t for t in boundaries if t > at), default=datetime.max.replace(tzinfo=UTC))
        windows = [{"start": timestamp(lo), "finish": timestamp(hi)}]
        activity = activities[str(move.activity_id)]
        if activity["windows"] is not None and activity["windows"] != windows:
            raise ValueError("Multiple movements for one activity require a joint access window.")
        activity["windows"] = windows


def _assignments(impact):
    return [
        {
            "id": str(a.activity_id),
            "start": timestamp(a.projected_start),
            "finish": timestamp(a.projected_finish),
        }
        for a in impact.schedule
        if a.projected_start is not None and a.projected_finish is not None
    ]


def contradiction_path(instance):
    """Search for a witness only. Lean independently proves the selected contradiction."""
    records = {a["id"]: a for a in instance["activities"]}
    graph = nx.DiGraph()
    graph.add_nodes_from(records)
    for edge in instance["edges"]:
        u, v = edge["source"], edge["target"]
        if edge["kind"] == "REQUIRES":
            u, v = v, u
        weight = records[u]["duration"] + edge["lag"]
        graph.add_edge(u, v, weight=max(graph.get_edge_data(u, v, {}).get("weight", 0), weight))

    for component in nx.strongly_connected_components(graph):
        if len(component) == 1 and not graph.has_edge(next(iter(component)), next(iter(component))):
            continue
        # A retry must reproduce the witness digest across Python hash seeds.
        for u in sorted(component):
            for v, data in graph[u].items():
                if v in component and data["weight"] > 0:
                    return [u, *nx.shortest_path(graph, v, u)]
    earliest, latest, parent = {}, {}, {}
    for uid, a in records.items():
        lower = a["releases"] + a["fixedStarts"] + [t - a["duration"] for t in a["fixedFinishes"]]
        upper = a["fixedStarts"] + [t - a["duration"] for t in a["fixedFinishes"] + a["deadlines"]]
        if a["windows"] is not None:
            if not a["windows"]:
                return [uid]
            upper.append(max(w["finish"] for w in a["windows"]) - a["duration"])
        earliest[uid], latest[uid] = max(lower, default=None), min(upper, default=None)
        if earliest[uid] is not None and latest[uid] is not None and earliest[uid] > latest[uid]:
            return [uid]
    if not nx.is_directed_acyclic_graph(graph):
        return []
    for u in nx.topological_sort(graph):
        if earliest[u] is None:
            continue
        if latest[u] is not None and earliest[u] > latest[u]:
            path = [u]
            while u in parent:
                u = parent[u]
                path.append(u)
            return list(reversed(path))
        for v, data in graph[u].items():
            bound = earliest[u] + data["weight"]
            if earliest[v] is None or bound > earliest[v]:
                earliest[v], parent[v] = bound, u
    return []


def _matches_spatial_basis(snapshot, edge, proof):
    from passage.intelligence.proofs.discovery import RULE, invalidation_keys

    if (proof.project_id, proof.world_version) != (snapshot.project_id, snapshot.world_version):
        return False
    if (proof.rule, proof.rule_version, proof.relationship_id) != (RULE, "1", edge.relationship_id):
        return False
    if not proof.after or proof.after.world_version != snapshot.world_version:
        return False
    moves = [m for m in snapshot.movements if m.activity_id == edge.source_id]
    changes = [
        c
        for c in snapshot.planned_site_changes
        if c.activity_id == edge.target_id and c.effective_at == proof.after.effective_at
    ]
    return any(
        proof.invalidation_keys == invalidation_keys(snapshot, move, change)
        for move in moves
        for change in changes
    )


def _needs_reviewed_projection(snapshot: ProjectSnapshot) -> bool:
    return any(
        e.kind == "REVIEW_DECIDED" and e.payload.get("target_type") == "DEPENDENCY"
        for e in snapshot.events
    )


def analysis_requests(
    snapshot: ProjectSnapshot, bundle: AnalysisBundle, *, filtered: bool = False,
    reviewed_discovery: DependencyDiscoveryResult | None = None,
) -> list[VerificationRequest]:
    if (bundle.project_id, bundle.world_version) != (snapshot.project_id, snapshot.world_version):
        raise ValueError("Analysis and verification snapshot scopes differ.")
    common = dict(
        project_id=snapshot.project_id,
        world_version=snapshot.world_version,
        analysis_id=bundle.run_id,
        source_digest=digest(snapshot.model_dump(mode="json")),
        assumptions=MODEL_ASSUMPTIONS,
    )
    if reviewed_discovery is None and _needs_reviewed_projection(snapshot):
        return [make_request(
            **common, certificate_type="schedule", certificate={},
            instance={"activities": [], "edges": []},
            inconclusive_reason="Dependency review decisions require a reviewed analysis projection.",
        )]
    discovery = reviewed_discovery if reviewed_discovery is not None else bundle.discovery
    impact = bundle.impact
    proposals = discovery.proposed_relationships if discovery else []
    try:
        instance, evidence, issues = normalize(snapshot, proposals)
    except ValueError as exc:
        instance, evidence, issues = {"activities": [], "edges": []}, [], [str(exc)]
    for obj in (discovery, impact):
        if obj and (obj.project_id, obj.world_version) != (
            snapshot.project_id,
            snapshot.world_version,
        ):
            issues.append("A computation output belongs to a different snapshot.")
    if discovery:
        proofs = {p.proof_id: p for p in discovery.proofs}
        for edge in proposals:
            proof = proofs.get(edge.proof_id)
            if (
                not proof
                or proof.status != "MODEL_VERIFIED"
                or proof.review_status == "REJECTED"
                or not _matches_spatial_basis(snapshot, edge, proof)
            ):
                issues.append(
                    "A proposed dependency lacks a current spatial proof for this snapshot."
                )
    common.update(unsupported_constraints=issues, evidence_ids=evidence)
    records = []
    # Each spatial implication uses the window premise and fixed closure, excluding the inferred edge.
    if discovery and not issues:
        for proof in discovery.proofs:
            edge = next((r for r in proposals if r.proof_id == proof.proof_id), None)
            if (
                not edge
                or proof.status != "MODEL_VERIFIED"
                or proof.review_status == "REJECTED"
                or not proof.after
            ):
                continue
            basis = deepcopy(instance)
            basis["edges"] = []
            move = next((a for a in basis["activities"] if a["id"] == str(edge.source_id)), None)
            if move is None:
                continue
            move["windows"] = [
                {
                    "start": timestamp(datetime.min.replace(tzinfo=UTC)),
                    "finish": timestamp(proof.after.effective_at),
                }
            ]
            assumption = (
                f"Spatial proof {proof.proof_id} supplies the closure at "
                f"{proof.after.effective_at.isoformat()} and excludes any later modeled route. "
                "The pre-closure interval is a necessary outer bound on access."
            )
            records.append(
                make_request(
                    **(
                        common
                        | {
                            "evidence_ids": sorted(
                                set(evidence) | {e.evidence_id for e in proof.evidence}
                            ),
                            "assumptions": [
                                *MODEL_ASSUMPTIONS,
                                assumption,
                                *proof.assumptions,
                                *proof.exclusions,
                            ],
                        }
                    ),
                    subject_id=proof.proof_id,
                    certificate_type="access",
                    instance=basis,
                    certificate={"movement": str(edge.source_id), "closure": str(edge.target_id)},
                )
            )

    kind, certificate, reason = "schedule", {}, None
    if filtered:
        reason = "The scoped finding output omits proposals required to reconstruct the entire scheduling basis."
    elif impact is None or impact.status not in {"FEASIBLE_IN_MODEL", "INFEASIBLE_IN_MODEL"}:
        reason = "Schedule computation produced no complete assignment or supported contradiction."
    elif not issues:
        if impact.status == "INFEASIBLE_IN_MODEL":
            kind = "infeasibility"
            path = contradiction_path(instance)
            certificate = {"path": path}
            if not path:
                reason = "No supported contradiction witness was found."
        else:
            certificate = {"assignments": _assignments(impact)}
            evidence_set = set(evidence)
            try:
                _windows_for_schedule(snapshot, impact, instance, evidence_set)
            except ValueError as exc:
                reason = str(exc)
            common["evidence_ids"] = sorted(evidence_set)
    if proposals:
        common["assumptions"] = [
            *MODEL_ASSUMPTIONS,
            "Proposed spatial precedence edges are conditional on their source geometry proofs.",
        ]
    records.append(
        make_request(
            **common,
            instance=instance,
            certificate=certificate,
            certificate_type=kind,
            inconclusive_reason=reason,
        )
    )
    if not issues and instance["activities"] and not filtered:
        graph = nx.DiGraph()
        graph.add_nodes_from(a["id"] for a in instance["activities"])
        for edge in instance["edges"]:
            u, v = edge["source"], edge["target"]
            if edge["kind"] == "REQUIRES":
                u, v = v, u
            graph.add_edge(u, v)
        origin = str(snapshot.movements[0].activity_id) if snapshot.movements else next(iter(graph))
        paths = {origin: [origin]}
        node_budget = 4096
        complete = True
        for u, v in nx.bfs_edges(graph, origin):
            if len(paths[u]) + 1 > node_budget:
                complete = False
                break
            paths[v] = [*paths[u], v]
            node_budget -= len(paths[v])
        if complete:
            records.append(
                make_request(
                    **common,
                    instance=instance,
                    certificate_type="reachable",
                    certificate={"origin": origin, "paths": list(paths.values())},
                )
            )
        path = (
            [str(u) for u in impact.critical_path_ids]
            if impact and len(impact.critical_path_ids) >= 2
            else max(paths.values(), key=len)
        )
        if len(path) > 1:
            records.append(
                make_request(
                    **common,
                    instance=instance,
                    certificate_type="dependency",
                    certificate={"path": path},
                )
            )
    return records


def recovery_requests(
    inputs: RecoveryInput, result: RecoveryResult, analysis_id: UUID,
    *, discoveries: dict[UUID, DependencyDiscoveryResult] | None = None,
) -> list[VerificationRequest]:
    from passage.intelligence.proofs import discover_dependencies

    snapshot = inputs.snapshot
    scope = (inputs.project_id, inputs.world_version)
    if scope != (result.project_id, result.world_version):
        raise ValueError("Recovery output and input scopes differ.")
    candidates = {c.scenario_id: c for c in result.candidates}
    missing_reviews = discoveries is None and _needs_reviewed_projection(snapshot)
    records = []
    for scenario in inputs.scenarios:
        candidate = candidates.get(scenario.scenario_id)
        kind = "recovery"
        certificate = {}
        instance = {"activities": [], "edges": []}
        issues = list(inputs.constraints)
        reason = None
        evidence = {eid for c in scenario.changes for eid in c.evidence_ids}
        source_digest = digest(
            {
                "snapshot": snapshot.model_dump(mode="json"),
                "scenario": scenario.model_dump(mode="json"),
                "allowed_actions": inputs.allowed_actions,
                "constraints": inputs.constraints,
                "windows": [w.model_dump(mode="json") for w in inputs.permitted_windows],
            }
        )
        try:
            if (
                scenario.project_id,
                scenario.parent_version,
            ) != scope or scenario.world_version != inputs.world_version:
                raise ValueError("Scenario differs from its parent project and world version.")
            if not candidate or (candidate.project_id, candidate.world_version) != scope:
                raise ValueError("No candidate output belongs to this scenario and parent version.")
            if any(c.kind not in inputs.allowed_actions for c in scenario.changes):
                issues.append("A scenario change falls outside the allowed actions.")
            if issues or candidate.status == "UNRESOLVED":
                raise ValueError(
                    " ".join(candidate.unresolved_requirements)
                    or "The recovery candidate has no supported schedule to verify."
                )
            if missing_reviews:
                raise ValueError("Dependency review decisions require a reviewed branch projection.")
            branch = changed_snapshot(snapshot, scenario.changes)
            if discoveries is None:
                discovery = discover_dependencies(DependencyDiscoveryInput(
                    project_id=inputs.project_id, world_version=inputs.world_version, snapshot=branch,
                ))
            else:
                discovery = discoveries.get(scenario.scenario_id)
                if discovery is None or (discovery.project_id, discovery.world_version) != scope:
                    raise ValueError("No reviewed dependency projection for this branch and version.")
            instance, schedule_sources, schedule_issues = normalize(
                branch, discovery.proposed_relationships
            )
            evidence.update(schedule_sources)
            issues.extend(schedule_issues)
            extra = []
            known_evidence = {ref.evidence_id for ref in snapshot.evidence}
            for change in scenario.changes:
                key = "expected_at" if change.kind == "UPDATE_ETA" else "start"
                at = timestamp(DATE.validate_python(change.parameters[key]))
                uid = f"intervention/{change.kind}/{change.entity_id}"
                windows = []
                for w in inputs.permitted_windows:
                    if (
                        w.entity_id == change.entity_id
                        and w.kind == change.kind
                        and set(w.evidence_ids) <= known_evidence
                    ):
                        windows.append(
                            {"start": timestamp(w.window.start), "finish": timestamp(w.window.end)}
                        )
                        evidence.update(w.evidence_ids)
                # A point activity captures the engine's inclusive permission semantics even at an endpoint.
                instance["activities"].append(_activity(uid, 0, fixed_starts=[at], windows=windows))
                # Connect the checked intervention point to the activity it releases.
                # A rescheduled planned start is a release under PASSAGE's scheduling rules.
                affected = (
                    [m.activity_id for m in branch.movements if m.equipment_id == change.entity_id]
                    if change.kind == "UPDATE_ETA"
                    else [change.entity_id]
                )
                if not affected:
                    issues.append("A hypothetical delivery has no mapped movement to release.")
                instance["edges"].extend(
                    {"source": uid, "target": str(target), "kind": "PRECEDES", "lag": 0}
                    for target in affected
                )
                extra.append({"id": uid, "start": at, "finish": at})
            if candidate.impact and candidate.impact.status == "INFEASIBLE_IN_MODEL":
                kind = "infeasibility"
                path = contradiction_path(instance)
                certificate = {"path": path}
                if not path:
                    reason = "No supported contradiction witness was found for the branch."
            elif (
                candidate.status != "MODEL_VERIFIED"
                or not candidate.impact
                or discovery.review_reasons
            ):
                reason = (
                    " ".join(candidate.unresolved_requirements or discovery.review_reasons)
                    or "The branch has no complete schedule and movement evaluation."
                )
            else:
                _windows_for_schedule(branch, candidate.impact, instance, evidence)
                certificate = {"assignments": [*_assignments(candidate.impact), *extra]}
        except OverflowError:
            reason = "A hypothetical schedule exceeds the representable date range."
        except (KeyError, ValueError) as exc:
            reason = str(exc)
        records.append(
            make_request(
                project_id=inputs.project_id,
                world_version=inputs.world_version,
                analysis_id=analysis_id,
                scenario_id=scenario.scenario_id,
                certificate_type=kind,
                instance=instance,
                certificate=certificate,
                evidence_ids=sorted(evidence),
                unsupported_constraints=issues,
                inconclusive_reason=reason,
                assumptions=[
                    *MODEL_ASSUMPTIONS,
                    "The hypothetical changes and evidence-backed permission intervals are supplied by this scenario. Proposed spatial precedences are conditional on the branch geometry.",
                ],
                source_digest=source_digest,
            )
        )
    return records
