"""Read versioned results and compute projections from the recorded snapshot."""

from datetime import datetime
from uuid import UUID

from passage.application.errors import PassageError
from passage.contracts.analysis import AnalysisBundle, DependencyProof
from passage.contracts.mcp import EvidenceLookup, RootCauseTrace
from passage.contracts.snapshot import ProjectSnapshot
from passage.persistence.platform import PlatformStore


def missing(project_id: UUID, record: str) -> PassageError:
    return PassageError(404, "NOT_FOUND", f"{record} was not found.", project_id=project_id)


def proof_for(store: PlatformStore, project_id: UUID, proof_id: UUID) -> DependencyProof:
    record = store.record(project_id, "proof", proof_id)
    proof = DependencyProof.model_validate(record.payload)
    changes = {"status": "STALE"} if record.historical else {}
    if review := store.maybe_record(project_id, "proof_review", proof_id):
        changes["review_status"] = review.payload["decision"]
    return proof.model_copy(update=changes)


def evidence_for(
    store: PlatformStore, project_id: UUID, reference_id: UUID, kind: str,
) -> EvidenceLookup:
    if kind == "proof":
        proof = proof_for(store, project_id, reference_id)
        return EvidenceLookup(project_id=project_id, world_version=proof.world_version, proof=proof)
    record = store.record(project_id, "evidence", reference_id)
    from passage.contracts.evidence import EvidenceReference

    reference = EvidenceReference.model_validate(record.payload)
    return EvidenceLookup(
        project_id=project_id, world_version=record.world_version, reference=reference,
        artifact=store.artifact(project_id, reference.artifact_id),
    )


def trace_for(store: PlatformStore, project_id: UUID, finding_id: UUID) -> RootCauseTrace:
    from passage.contracts.analysis import AnomalyFinding

    record = store.record(project_id, "finding", finding_id)
    finding = AnomalyFinding.model_validate(record.payload)
    snapshot = store.snapshot(project_id, record.world_version)
    evidence_ids = {evidence.evidence_id for evidence in finding.evidence}
    focus = set(finding.affected_ids)
    return RootCauseTrace(
        project_id=project_id, world_version=record.world_version, finding_id=finding_id,
        evidence=finding.evidence,
        event_ids=[event.event_id for event in snapshot.events if evidence_ids.intersection(event.evidence_ids)],
        relationships=[
            edge for edge in snapshot.relationships
            if focus.intersection({edge.source_id, edge.target_id}) and evidence_ids.intersection(edge.evidence_ids)
        ],
        limitations=finding.limitations,
    )


def save_bundle(store: PlatformStore, bundle: AnalysisBundle) -> AnalysisBundle:
    result = store.save_analysis(bundle)
    store.audit(bundle.project_id, "ANALYSIS_COMPLETED", world_version=bundle.world_version,
                duration_ms=bundle.metrics.duration_ms,
                details={"run_id": str(bundle.run_id), "model_id": bundle.metrics.model_id})
    return result

def projected_snapshot(
    snapshot: ProjectSnapshot, at: datetime | None,
) -> ProjectSnapshot:
    if at is None:
        return snapshot
    from passage.intelligence.spatial.state import geometry_at

    try:
        geometry = geometry_at(snapshot, at) if snapshot.geometry else None
    except ValueError:
        raise PassageError(422, "VALIDATION_ERROR", "The geometry cannot be projected at this time.",
                           project_id=snapshot.project_id) from None
    return snapshot.model_copy(update={"effective_at": at, "geometry": geometry})
