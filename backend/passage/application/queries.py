"""Read versioned results and compute projections from the recorded snapshot."""

import hashlib
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid5

from passage.application.errors import PassageError
from passage.contracts.analysis import AnalysisBundle, DependencyProof
from passage.contracts.geometry import ObservationProposal
from passage.contracts.mcp import EvidenceLookup, RootCauseTrace
from passage.contracts.snapshot import ProjectSnapshot
from passage.persistence.platform import PlatformStore

from .verification import Check, with_matching_checks


def missing(project_id: UUID, record: str) -> PassageError:
    return PassageError(404, "NOT_FOUND", f"{record} was not found.", project_id=project_id)


def proof_for(store: PlatformStore, project_id: UUID, proof_id: UUID) -> DependencyProof:
    record = store.record(project_id, "proof", proof_id)
    proof = DependencyProof.model_validate(record.payload)
    changes = {"status": "STALE"} if record.historical else {}
    if review := store.maybe_record(project_id, "proof_review", proof_id):
        changes["review_status"] = review.payload["decision"]
        if not record.historical and changes["review_status"] == "REJECTED":
            changes["status"] = "REJECTED"
    return proof.model_copy(update=changes)


def observation_for(
    store: PlatformStore, project_id: UUID, observation_id: UUID,
) -> ObservationProposal:
    record = store.record(project_id, "observation", observation_id)
    proposal = ObservationProposal.model_validate(record.payload)
    current = store.snapshot(project_id)
    decision = next(
        (item.review_status for item in current.observations if item.observation_id == observation_id),
        proposal.review_status,
    )
    return proposal.model_copy(update={"review_status": decision})


def proof_basis(snapshot: ProjectSnapshot, proof: DependencyProof) -> UUID:
    """Use the modeled dependency inputs and source revisions across world versions."""
    def semantic(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: semantic(item) for key, item in value.items() if key != "world_version"}
        if isinstance(value, list):
            return [semantic(item) for item in value]
        return value

    data = snapshot.model_dump(mode="json")
    proof_data = proof.model_dump(
        mode="json", exclude={
            "proof_id", "run", "invalidation_keys", "status", "review_status", "supersedes_proof_id",
        },
    )
    proof_data["evidence"].sort(key=lambda ref: ref["evidence_id"])
    proof_data["algorithm"] = proof.run.algorithm
    proof_data["algorithm_version"] = proof.run.algorithm_version
    data["observations"] = [
        item for item in data["observations"]
        if item["review_status"] == "APPROVED" and item["recorded_at"] <= data["version"]["recorded_at"]
    ]
    basis = semantic({
        key: data[key]
        for key in ("geometry", "movements", "equipment", "planned_site_changes", "observations", "relationships")
    } | {"proof": proof_data})
    fingerprint = hashlib.sha256(json.dumps(basis, sort_keys=True).encode()).hexdigest()
    return uuid5(snapshot.project_id, "dependency-review:" + fingerprint)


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


def save_bundle(store: PlatformStore, bundle: AnalysisBundle, checks: list[Check]) -> AnalysisBundle:
    store.get_project(bundle.project_id, lock=True)
    stored = store.save_analysis(bundle)
    result = with_matching_checks(store, bundle.run_id, stored, bundle, checks)
    if result is not stored:
        store.put_record(bundle.project_id, bundle.world_version, "analysis", bundle.run_id,
                         result.model_dump(mode="json"), replace=True)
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
