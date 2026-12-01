"""Continuous-calendar finish-to-start scheduling with explicit hard bounds."""

from datetime import timedelta

import networkx as nx
from pydantic import TypeAdapter

from passage.contracts.analysis import ActivityImpact, ImpactAnalysisInput, ImpactAnalysisResult
from passage.contracts.common import TimeInterval, Timestamp

from ..graph import build_graph, schedule_graph
from ..support import resolve, scope

DATE = TypeAdapter(Timestamp)
ASSUMPTIONS = [
    "Continuous 24-hour calendar, finish-to-start links and recorded nonnegative lags.",
    "Planned starts are release times. Geometry-changing activities keep the supplied effective time.",
    "A day-only delivery estimate uses the interval end as a conservative availability bound.",
]


def arrival_for(snapshot, equipment_id):
    lines = {o.order_line_id for o in snapshot.order_lines if o.equipment_id == equipment_id}
    if len(lines) != 1:
        return None
    events = [
        d
        for d in snapshot.deliveries
        if d.order_line_id in lines and d.recorded_at <= snapshot.version.recorded_at
    ]
    if not events:
        return None
    actual = [e for e in events if e.kind == "DELIVERED"]
    latest = max(actual or events, key=lambda d: d.recorded_at)
    return latest.delivered_at or latest.expected_at or latest.expected_interval.end


def changed_snapshot(snapshot, changes):
    """Return isolated standardized records. Reject unsupported or contradictory edits."""
    s = snapshot.model_copy(deep=True)
    evidence_ids = {e.evidence_id for e in s.evidence}
    seen = set()
    for c in changes:
        if not c.evidence_ids or not set(c.evidence_ids) <= evidence_ids:
            raise ValueError("A scenario change requires resolved source evidence.")
        if (c.entity_id, c.kind) in seen:
            raise ValueError("Conflicting edits to the same scenario input.")
        seen.add((c.entity_id, c.kind))
        if c.kind == "UPDATE_ETA":
            if set(c.parameters) != {"expected_at"}:
                raise ValueError("An ETA edit requires one timezone-aware expected_at.")
            date = DATE.validate_python(c.parameters["expected_at"])
            lines = {o.order_line_id for o in s.order_lines if o.equipment_id == c.entity_id}
            events = [
                e
                for e in s.deliveries
                if e.order_line_id in lines and e.recorded_at <= s.version.recorded_at
            ]
            if len(lines) != 1 or not events or any(e.kind == "DELIVERED" for e in events):
                raise ValueError("An unambiguous outstanding delivery is required for an ETA edit.")
            event = max(events, key=lambda d: d.recorded_at)
            s.deliveries = [
                e.model_copy(
                    update={
                        "expected_at": date,
                        "expected_interval": None,
                        "evidence_ids": list(c.evidence_ids),
                    }
                )
                if e.event_id == event.event_id
                else e
                for e in s.deliveries
            ]
        elif c.kind == "RESCHEDULE_ACTIVITY":
            if set(c.parameters) != {"start"}:
                raise ValueError("A schedule edit requires one timezone-aware start.")
            at = DATE.validate_python(c.parameters["start"])
            a = next((a for a in s.activities if a.activity_id == c.entity_id), None)
            if a is None or not a.planned or a.fixed_start or a.fixed_finish or a.duration_s == 0:
                raise ValueError("This activity has no editable planned interval.")
            shift = at - a.planned.start
            a.planned = TimeInterval(start=at, end=at + timedelta(seconds=a.duration_s))
            s.planned_site_changes = [
                g.model_copy(update={"effective_at": g.effective_at + shift})
                if g.activity_id == a.activity_id
                else g
                for g in s.planned_site_changes
            ]
        else:
            raise ValueError(f"Unsupported scenario edit {c.kind}.")
    return s


def analyze_impact(input: ImpactAnalysisInput) -> ImpactAnalysisResult:
    result = ImpactAnalysisResult(
        **scope(input),
        status="INCONCLUSIVE",
        assumptions=list(ASSUMPTIONS),
        limitations=[
            "Resource capacity, working shifts and electrical behavior are outside this schedule."
        ],
    )
    try:
        s = changed_snapshot(input.snapshot, input.changes)
    except ValueError as exc:
        result.unresolved_constraints.append(str(exc))
        return result
    graph, issues = schedule_graph(s, input.proposed_relationships)
    activities = {a.activity_id: a for a in s.activities}
    if not activities:
        issues.append("No scheduled activities.")
    releases, fixed, finishes, starts, critical_parent = {}, {}, {}, {}, {}
    ids = {u for a in s.activities for u in a.evidence_ids}
    ids.update(u for c in input.changes for u in c.evidence_ids)
    ids.update(
        u
        for r in [*build_graph(s).relationships, *input.proposed_relationships]
        for u in r.evidence_ids
    )
    for c in s.planned_site_changes:
        ids.update(c.evidence_ids)
        if c.activity_id in fixed and fixed[c.activity_id] != c.effective_at:
            issues.append(
                "Multiple geometry events for one activity need an explicit start offset."
            )
        fixed[c.activity_id] = c.effective_at
    for m in s.movements:
        at = arrival_for(s, m.equipment_id)
        if at is None:
            issues.append(f"Movement {m.activity_id} is missing delivery availability.")
        else:
            releases[m.activity_id] = max(at, releases.get(m.activity_id, at))
    ids.update(
        u for d in s.deliveries if d.recorded_at <= s.version.recorded_at for u in d.evidence_ids
    )
    result.evidence = resolve(s.evidence, ids)
    if set(ids) != {e.evidence_id for e in result.evidence}:
        issues.append("Schedule evidence is incomplete.")
    if not nx.is_directed_acyclic_graph(graph):
        result.status = "INFEASIBLE_IN_MODEL"
        result.unresolved_constraints.append(
            "The scheduling dependencies contain a directed cycle."
        )
        return result
    if issues:
        result.unresolved_constraints.extend(issues)
        return result
    order = list(nx.topological_sort(graph))
    for uid in order:
        a = activities[uid]
        if a.calendar != "CONTINUOUS_DAY":
            result.unresolved_constraints.append(f"Unsupported calendar for {uid}.")
            return result
        initial = [
            t
            for t in (
                a.earliest_start,
                a.planned.start if a.planned else None,
                a.baseline.start if a.baseline and not a.planned else None,
                a.fixed_start,
                fixed.get(uid),
                releases.get(uid),
            )
            if t
        ]
        if a.fixed_finish:
            initial.append(a.fixed_finish - timedelta(seconds=a.duration_s))
        predecessors = {
            p: finishes[p] + timedelta(seconds=graph[p][uid]["lag"])
            for p in graph.predecessors(uid)
        }
        if not initial and not predecessors:
            result.unresolved_constraints.append(f"Missing schedule anchor for {uid}.")
            return result
        start = max([*initial, *predecessors.values()])
        finish = start + timedelta(seconds=a.duration_s)
        if (
            (a.fixed_start and start != a.fixed_start)
            or (uid in fixed and start != fixed[uid])
            or (a.fixed_finish and finish != a.fixed_finish)
            or (a.latest_finish and finish > a.latest_finish)
        ):
            result.status = "INFEASIBLE_IN_MODEL"
            result.unresolved_constraints.append(
                f"Activity {uid} cannot meet its fixed date or finish bound."
            )
            return result
        starts[uid], finishes[uid] = start, finish
        critical_parent[uid] = next((p for p, t in predecessors.items() if t == start), None)
    project_end = max(finishes.values())
    latest_starts = {}
    for uid in reversed(order):
        a = activities[uid]
        bounds = [
            project_end,
            *(
                latest_starts[v] - timedelta(seconds=graph[uid][v]["lag"])
                for v in graph.successors(uid)
            ),
        ]
        bounds.extend(t for t in (a.fixed_finish, a.latest_finish) if t)
        latest = min(bounds) - timedelta(seconds=a.duration_s)
        latest_starts[uid] = min(t for t in (latest, a.fixed_start, fixed.get(uid)) if t)
    milestones = {e.entity_id for e in s.entities if e.type == "MILESTONE"}
    for uid in order:
        a = activities[uid]
        delta = int((finishes[uid] - a.baseline.end).total_seconds()) if a.baseline else None
        impact = ActivityImpact(
            activity_id=uid,
            baseline=a.baseline,
            projected=TimeInterval(start=starts[uid], end=finishes[uid]) if a.duration_s else None,
            projected_start=starts[uid],
            projected_finish=finishes[uid],
            finish_delta_s=delta,
            total_float_s=int((latest_starts[uid] - starts[uid]).total_seconds()),
            propagation_relationship_ids=[
                r
                for p in graph.predecessors(uid)
                if finishes[p] + timedelta(seconds=graph[p][uid]["lag"]) == starts[uid]
                for r in graph[p][uid]["ids"]
            ],
        )
        result.schedule.append(impact)
        if delta != 0:
            result.affected_activities.append(impact)
        if uid in milestones or a.duration_s == 0:
            result.milestone_effects.append(impact)
    uid = max(order, key=finishes.get)
    while uid is not None:
        result.critical_path_ids.insert(0, uid)
        uid = critical_parent[uid]
    functional = nx.DiGraph()
    for r in build_graph(s).relationships:
        if r.type == "REQUIRES" and r.status in {"RECORDED", "HUMAN_REVIEWED"}:
            functional.add_edge(r.target_id, r.source_id)
    affected = {a.activity_id for a in result.affected_activities} | {
        c.entity_id for c in input.changes
    }
    result.potentially_affected_ids = sorted(
        {v for u in affected if u in functional for v in nx.descendants(functional, u)}
    )
    result.status = "FEASIBLE_IN_MODEL"
    return result
