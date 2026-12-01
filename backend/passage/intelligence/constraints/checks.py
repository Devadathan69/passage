"""Evidence-backed planning violations and missing prerequisites for review."""

from datetime import timedelta

import networkx as nx
from shapely import Polygon

from passage.contracts.analysis import AnomalyFinding, ConstraintCheckInput, ConstraintCheckResult

from ..graph import schedule_graph
from ..support import confidence, identity, resolve, scope
from ..temporal import arrival_for


def detect_anomalies(input: ConstraintCheckInput) -> ConstraintCheckResult:
    s = input.snapshot
    result = ConstraintCheckResult(**scope(s), status="COMPLETE")
    selected = set(input.entity_ids)

    def add(category, affected, actual, required, summary, evidence, *, uncertain=False, proofs=()):
        if selected and not selected.intersection(affected):
            return
        if not evidence:
            result.limitations.append(summary + " Needs source evidence.")
            return
        result.findings.append(
            AnomalyFinding(
                **scope(s),
                finding_id=identity(
                    s.project_id, s.world_version, category, affected, actual, required
                ),
                category=category,
                severity="MEDIUM" if uncertain else "HIGH",
                determination="REVIEW_REQUIRED" if uncertain else "VIOLATION_IN_MODEL",
                affected_ids=affected,
                actual=actual,
                required=required,
                summary=summary,
                evidence=evidence,
                proof_ids=list(proofs),
                proposed_action="Review the source records and the affected plan with the responsible coordinator.",
                review_status="REVIEW_REQUIRED",
                resolution_status="OPEN",
                confidence=confidence(source_linked=True, inputs_complete=not uncertain),
                limitations=["Applies to the supplied model and planning calendar."],
            )
        )

    activities = {a.activity_id: a for a in s.activities}
    mapped = {m.equipment_id for m in s.movements}
    for order in s.order_lines:
        if order.equipment_id not in mapped:
            add(
                "CONTEXT",
                [order.equipment_id],
                "No movement mapping",
                "One linked destination and route",
                "Equipment movement needs spatial context.",
                resolve(s.evidence, order.evidence_ids),
                uncertain=True,
            )
    for m in s.movements:
        a = activities.get(m.activity_id)
        eta = arrival_for(s, m.equipment_id)
        sources = set(m.evidence_ids)
        lines = {o.order_line_id for o in s.order_lines if o.equipment_id == m.equipment_id}
        deliveries = [
            d
            for d in s.deliveries
            if d.order_line_id in lines and d.recorded_at <= s.version.recorded_at
        ]
        sources.update(uid for d in deliveries for uid in d.evidence_ids)
        if a:
            sources.update(a.evidence_ids)
        refs = resolve(s.evidence, sources)
        if (
            not a
            or not a.planned
            or not eta
            or not any(e.entity_id == m.equipment_id for e in s.equipment)
        ):
            add(
                "CONTEXT",
                [m.activity_id, m.equipment_id],
                "Missing input",
                "Schedule, envelope and arrival",
                "Movement has incomplete planning inputs.",
                refs,
                uncertain=True,
            )
            continue
        if a.planned.start < eta:
            add(
                "TEMPORAL",
                [m.activity_id, m.equipment_id],
                a.planned.start.isoformat(),
                eta.isoformat(),
                "The planned move starts before the modeled delivery availability.",
                refs,
            )
        for p in input.proofs:
            if (p.project_id, p.world_version, p.status) != (
                s.project_id,
                s.world_version,
                "MODEL_VERIFIED",
            ):
                continue
            for change in s.planned_site_changes:
                edge_id = identity(s.project_id, p.rule, m.activity_id, change.activity_id)
                if p.relationship_id != edge_id:
                    continue
                if (
                    max(a.planned.start, eta) + timedelta(seconds=a.duration_s)
                    > change.effective_at
                ):
                    add(
                        "SPATIAL",
                        [m.equipment_id, m.activity_id, change.activity_id],
                        eta.isoformat(),
                        change.effective_at.isoformat(),
                        "The forecast move cannot finish before the modeled access closure.",
                        resolve(
                            [*refs, *p.evidence], {e.evidence_id for e in [*refs, *p.evidence]}
                        ),
                        proofs=[p.proof_id],
                    )
    for obs in s.observations:
        if (
            obs.observed_at > s.effective_at
            or obs.recorded_at > s.version.recorded_at
            or obs.review_status == "REJECTED"
            or not obs.footprint
        ):
            continue
        if len(obs.entity_candidates) != 1 or s.geometry is None:
            result.limitations.append("Observed footprint needs a mapped model element.")
            continue
        uid = obs.entity_candidates[0]
        planned = [
            e for e in s.geometry.elements if e.entity_id == uid and e.planning_role == "OBSTACLE"
        ]
        observed = Polygon(obs.footprint)
        if (
            len(planned) == 1
            and observed.is_valid
            and not observed.equals_exact(
                Polygon(planned[0].footprint, planned[0].holes), 0.001, normalize=True
            )
            and observed.symmetric_difference(Polygon(planned[0].footprint, planned[0].holes)).area
            > 0.001
        ):
            add(
                "OBSERVATION",
                [uid],
                "Observed footprint differs",
                "Recorded footprint",
                "The tagged obstacle has a different footprint from the model.",
                [*obs.evidence, *resolve(s.evidence, planned[0].evidence_ids)],
                uncertain=True,
            )
    for motion in input.motion_results:
        if (motion.project_id, motion.world_version) != (
            s.project_id,
            s.world_version,
        ) or not motion.equipment_id:
            result.limitations.append("Ignored an unscoped or stale motion result.")
            continue
        if motion.status != "FEASIBLE_IN_MODEL":
            add(
                "SPATIAL",
                [motion.equipment_id, *motion.blocking_geometry_ids],
                motion.status,
                "FEASIBLE_IN_MODEL",
                motion.explored_domain or "The route requires review.",
                motion.evidence,
                uncertain=motion.status != "BLOCKED_IN_MODEL",
            )
    graph, issues = schedule_graph(s)
    result.limitations.extend(issues)
    if not nx.is_directed_acyclic_graph(graph):
        cycle = nx.find_cycle(graph)
        ids = {uid for u, v in cycle for uid in graph[u][v]["ids"]}
        add(
            "DEPENDENCY",
            [u for u, _ in cycle],
            "Cycle",
            "Acyclic schedule",
            "The recorded precedence graph contains a cycle.",
            resolve(
                s.evidence,
                [
                    eid
                    for r in s.relationships
                    if r.relationship_id in ids
                    for eid in r.evidence_ids
                ],
            ),
        )
    for u, v, data in graph.edges(data=True):
        a, b = activities[u], activities[v]
        if (
            a.planned
            and b.planned
            and (b.planned.start - a.planned.end).total_seconds() < data["lag"]
        ):
            edges = [r for r in s.relationships if r.relationship_id in data["ids"]]
            category = "FUNCTIONAL" if any(r.type == "REQUIRES" for r in edges) else "TEMPORAL"
            add(
                category,
                [u, v],
                b.planned.start.isoformat(),
                a.planned.end.isoformat(),
                "A scheduled task starts before its recorded prerequisite permits.",
                resolve(
                    s.evidence,
                    [
                        *a.evidence_ids,
                        *b.evidence_ids,
                        *(uid for r in edges for uid in r.evidence_ids),
                    ],
                ),
            )
    if result.findings or result.limitations:
        result.status = "REVIEW_REQUIRED"
    return result
