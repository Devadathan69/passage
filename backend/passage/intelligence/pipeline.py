"""Run the deterministic reasoning slice without database or network calls."""

from time import perf_counter

from passage.contracts.analysis import (
    AnalysisBundle,
    ConstraintCheckInput,
    DependencyDiscoveryInput,
    ImpactAnalysisInput,
    RunMetrics,
)
from passage.contracts.snapshot import AnalysisScope, ProjectSnapshot

from .constraints import detect_anomalies
from .proofs import discover_dependencies
from .support import confidence, identity
from .support import scope as project_scope
from .temporal import analyze_impact


def run_analysis(snapshot: ProjectSnapshot, scope: AnalysisScope) -> AnalysisBundle:
    if project_scope(scope) != project_scope(snapshot):
        raise ValueError("Scope must match snapshot project and world version.")
    if scope.scenario_id:
        raise ValueError("Use the isolated recovery interface for a hypothetical branch.")
    start = perf_counter()
    s = snapshot.model_copy(update={"effective_at": scope.effective_at})
    selected = set(scope.entity_ids)
    moves = [
        m.activity_id for m in s.movements if {m.equipment_id, m.activity_id, m.floor_id} & selected
    ]
    # Check all dependencies for schedule integrity. Scope filters the reported findings and proofs.
    discovery = discover_dependencies(DependencyDiscoveryInput(**project_scope(s), snapshot=s))
    checks = detect_anomalies(
        ConstraintCheckInput(
            **project_scope(s), snapshot=s, proofs=discovery.proofs, entity_ids=list(selected)
        )
    )
    impact = analyze_impact(
        ImpactAnalysisInput(
            **project_scope(s), snapshot=s, proposed_relationships=discovery.proposed_relationships
        )
    )
    if selected:
        rels = [
            r
            for r in discovery.proposed_relationships
            if {r.source_id, r.target_id} & (selected | set(moves))
        ]
        ids = {r.proof_id for r in rels}
        discovery = discovery.model_copy(
            update={
                "proposed_relationships": rels,
                "proofs": [p for p in discovery.proofs if p.proof_id in ids],
            }
        )
    evidence = {e.evidence_id: e for e in impact.evidence}
    for output in [*checks.findings, *discovery.proofs]:
        evidence.update((e.evidence_id, e) for e in output.evidence)
    limits = [
        *discovery.review_reasons,
        *checks.limitations,
        *impact.unresolved_constraints,
        *impact.limitations,
    ]
    status = "REVIEW_REQUIRED" if checks.findings or discovery.proofs else "COMPLETE"
    if (
        discovery.review_reasons
        or impact.status == "INCONCLUSIVE"
        or not s.geometry
        or not s.movements
    ):
        status = "INCONCLUSIVE"
    elif impact.status == "INFEASIBLE_IN_MODEL":
        status = "REVIEW_REQUIRED"
    return AnalysisBundle(
        **project_scope(s),
        run_id=identity(
            s.project_id,
            s.model_dump(mode="json"),
            scope.model_dump(mode="json"),
            "atlas-analysis/1",
        ),
        status=status,
        summary=f"{len(discovery.proofs)} proposed dependencies, {len(checks.findings)} findings. Schedule: {impact.status}.",
        evidence=list(evidence.values()),
        confidence=confidence(
            source_linked=bool(evidence), complete_inputs=status != "INCONCLUSIVE"
        ),
        findings=[f.finding_id for f in checks.findings],
        proof_ids=[p.proof_id for p in discovery.proofs],
        finding_records=checks.findings,
        discovery=discovery,
        impact=impact,
        limitations=limits,
        metrics=RunMetrics(duration_ms=(perf_counter() - start) * 1000),
    )
