"""Publish checks with their originating analysis and reproduce only stored inputs."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, TypeVar
from uuid import UUID

from passage.contracts.analysis import AnalysisBundle, RecoveryResult
from passage.contracts.common import Contract, WorldVersion
from passage.intelligence.verification import VerificationRequest, VerificationResult, verify
from passage.intelligence.verification.protocol import Status
from passage.persistence.platform import PlatformStore, StoredRecord

from .errors import PassageError

if TYPE_CHECKING:
    from .workflow import Principal, Workflow

Check = tuple[VerificationRequest, VerificationResult]
Category = Literal["schedule", "infeasibility", "dependency", "recovery"]


class RecordedVerification(VerificationResult):
    recorded_status: Status


class VerificationList(Contract):
    items: list[RecordedVerification]
    next_offset: int | None = None


def check_requests(requests: Iterable[VerificationRequest], project_id: UUID,
                   version: int, analysis_id: UUID) -> list[Check]:
    checks = []
    for request in requests:
        result = verify(
            request, project_id=project_id, world_version=version, analysis_id=analysis_id,
            scenario_id=request.scenario_id, expected_input_digest=request.input_digest,
        )
        checks.append((request, result))
    return checks


def save_checks(store: PlatformStore, project_id: UUID, version: int, checks: list[Check]) -> list[UUID]:
    """Caller holds the project lock. Preserve the first measurement for an identical check."""
    ids = []
    for req, result in checks:
        if (req.project_id, req.world_version) != (project_id, version) or (
            result.project_id, result.world_version
        ) != (project_id, version):
            raise PassageError(409, "CONFLICT", "Verification belongs to a different snapshot.", project_id=project_id)
        key = result.verification_id
        store.put_record(project_id, version, "formal_certificate", key, req.model_dump(mode="json"))
        prior = store.maybe_record(project_id, "formal_result", key)
        if prior is None:
            store.put_record(project_id, version, "formal_result", key, result.model_dump(mode="json"))
        ids.append(key)
    return ids


Output = TypeVar("Output", AnalysisBundle, RecoveryResult)


def with_matching_checks(store: PlatformStore, run_id: UUID, stored: Output,
                         computed: Output, checks: list[Check]) -> Output:
    """Keep the first computation and attach only attempts that describe its actual output."""
    if not checks:
        return stored
    excluded = {"verification_ids": True}
    if isinstance(stored, AnalysisBundle):
        excluded.update({
            "metrics": {"duration_ms"},
            "discovery": {"proofs": {"__all__": {"run": {"duration_ms"}}}},
        })
    if stored is not computed and stored.model_dump(exclude=excluded) != computed.model_dump(exclude=excluded):
        return stored
    new = [(req, res) for req, res in checks if res.verification_id not in stored.verification_ids]
    if not new:
        return stored
    if any(req.analysis_id != run_id or res.analysis_id != run_id for req, res in new):
        raise PassageError(409, "CONFLICT", "Verification belongs to another computation.", project_id=stored.project_id)
    if stored.verification_ids:
        # A retry can recover from a verifier outage. Pin each new attempt to an original witness.
        witnesses = {
            result_for(store, stored.project_id, key).certificate_digest for key in stored.verification_ids
        }
        new = [(req, res) for req, res in new if req.certificate_digest in witnesses]
    ids = save_checks(store, stored.project_id, stored.world_version, new)
    if not ids:
        return stored
    return stored.model_copy(update={"verification_ids": list(dict.fromkeys([*stored.verification_ids, *ids]))})


def save_recovery(store: PlatformStore, run_id: UUID, computed: RecoveryResult,
                  checks: list[Check], *, inputs: dict | None = None) -> RecoveryResult:
    project_id, version = computed.project_id, computed.world_version
    store.get_project(project_id, lock=True)
    kind = "recovery" if inputs is not None else "scenario_result"
    row = store.maybe_record(project_id, kind, run_id)
    if row:
        if row.world_version != version or (inputs is not None and row.payload["inputs"] != inputs):
            raise PassageError(409, "CONFLICT", "Recovery belongs to different inputs.", project_id=project_id)
        stored = RecoveryResult.model_validate(row.payload["result"] if inputs is not None else row.payload)
    else:
        stored = computed
    linked = with_matching_checks(store, run_id, stored, computed, checks)
    if row is None or linked is not stored:
        payload = linked.model_dump(mode="json")
        store.put_record(project_id, version, kind, run_id,
                         {"inputs": inputs, "result": payload} if inputs is not None else payload, replace=bool(row))
    return linked


def display_result(record: StoredRecord) -> RecordedVerification:
    payload = dict(record.payload)
    payload["recorded_status"] = payload["status"]
    if record.historical:
        payload["status"] = "STALE"
    return RecordedVerification.model_validate(payload)


def result_for(store: PlatformStore, project_id: UUID, key: UUID) -> RecordedVerification:
    return display_result(store.record(project_id, "formal_result", key))


def certificate_for(store: PlatformStore, project_id: UUID, key: UUID) -> VerificationRequest:
    return VerificationRequest.model_validate(store.record(project_id, "formal_certificate", key).payload)


def replay(workflow: Workflow, principal: Principal, project_id: UUID, key: UUID,
           world_version: WorldVersion, kind: Category | None = None) -> RecordedVerification:
    from .workflow import check_version, invalid

    with workflow.project(project_id, principal, write=True) as store:
        original = result_for(store, project_id, key)
        check_version(project_id, original.world_version, world_version)
        if kind and original.certificate_type != kind and not (
            kind == "dependency" and original.certificate_type in {"access", "reachable"}
            or kind == "recovery" and original.scenario_id and original.certificate_type == "infeasibility"
        ):
            raise invalid("The requested checker does not match the recorded certificate.", project_id)
        if original.status == "STALE":
            return original
        req = certificate_for(store, project_id, key)
    result = verify(req, project_id=project_id, world_version=world_version,
                    analysis_id=original.analysis_id, scenario_id=original.scenario_id,
                    expected_input_digest=original.input_digest,
                    expected_certificate_digest=original.certificate_digest)
    with workflow.project(project_id, principal, write=True) as store:
        store.get_project(project_id, lock=True)
        save_checks(store, project_id, world_version, [(req, result)])
        if key != result.verification_id:
            attach_replay(store, original, result.verification_id)
        return result_for(store, project_id, result.verification_id)


def attach_replay(store: PlatformStore, original: RecordedVerification, new_id: UUID) -> None:
    """Append a new outcome alongside its original attempt, keeping old references resolvable."""
    kinds = ("scenario_result", "recovery") if original.scenario_id else ("analysis",)
    for kind in kinds:
        row = store.maybe_record(original.project_id, kind, original.analysis_id)
        if row is None:
            continue
        payload = row.payload
        target = payload["result"] if kind == "recovery" else payload
        ids = target.get("verification_ids", [])
        if str(original.verification_id) not in ids or str(new_id) in ids:
            return
        target = {**target, "verification_ids": [*ids, str(new_id)]}
        store.put_record(row.project_id, row.world_version, kind, row.record_id,
                         {**payload, "result": target} if kind == "recovery" else target, replace=True)
        return
