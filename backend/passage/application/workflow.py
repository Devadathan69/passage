"""Project-scoped writes and durable dispatch shared by API and MCP."""

import hashlib
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO
from uuid import UUID, uuid4, uuid5

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from passage.contracts.analysis import DependencyProof, RecoveryScenario
from passage.contracts.evidence import Artifact, EvidenceReference, WholeArtifact
from passage.contracts.geometry import CaptureInput, ObservationProposal
from passage.contracts.jobs import JobStatus
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import (
    ProjectEvent,
    ReviewDecisionRequest,
    ReviewDecisionResult,
    WorldVersionRecord,
)
from passage.persistence.models import JobRow
from passage.persistence.platform import PlatformStore
from passage.settings import Settings
from passage.storage.local import LocalArtifactStore

from .commands import (
    CaptureCommand,
    CaptureProfile,
    ImportCommand,
    MatchCorrectionCommand,
    MatchReviewRecord,
    QueuedCommand,
    ScenarioCommand,
    ScenarioRunCommand,
)
from .errors import PassageError
from .inputs import read_artifact, register_stream, verified_artifact_path
from .queries import proof_basis

Principal = str | None


def invalid(message: str, project_id: UUID) -> PassageError:
    return PassageError(422, "VALIDATION_ERROR", message, project_id=project_id)


def check_version(project_id: UUID, actual: int, expected: int) -> None:
    if actual != expected:
        raise PassageError(409, "CONFLICT", "The project version has changed.", project_id=project_id)


def resolve_waiting_jobs(
    store: PlatformStore, project_id: UUID, operation: str, result_id: UUID, *, approved: bool,
) -> None:
    rows = store.session.scalars(select(JobRow).where(
        JobRow.project_id == project_id, JobRow.operation == operation,
        JobRow.result_id == result_id, JobRow.status == "WAITING_FOR_REVIEW",
    ).with_for_update().execution_options(populate_existing=True))
    for row in rows:
        error = None if approved else PassageError(
            409, "CONFLICT", "The result was rejected in project review.",
            project_id=project_id, operation=operation,
        ).response
        store._close_job(
            row, status="SUCCEEDED" if approved else "FAILED_FINAL", now=datetime.now(UTC),
            result_id=result_id, error=error,
        )


def advance(snapshot: ProjectSnapshot) -> ProjectSnapshot:
    world_version = snapshot.world_version + 1
    return snapshot.model_copy(update={
        "world_version": world_version,
        "project": snapshot.project.model_copy(update={"world_version": world_version}),
        "version": snapshot.version.model_copy(update={
            "world_version": world_version, "parent_version": snapshot.world_version, "event_ids": [],
        }),
        "geometry": snapshot.geometry.model_copy(update={"world_version": world_version})
        if snapshot.geometry else None,
    })


def with_event(
    snapshot: ProjectSnapshot, *, kind: str, key: str, evidence_ids: list[UUID],
    payload: dict, source: str, layer: str = "PLANNED",
) -> tuple[ProjectSnapshot, ProjectEvent]:
    now = max(datetime.now(UTC), snapshot.version.recorded_at,
              *(item.recorded_at for item in snapshot.deliveries))
    event = ProjectEvent(
        project_id=snapshot.project_id, world_version=snapshot.world_version,
        event_id=uuid5(snapshot.project_id, key), sequence=snapshot.world_version,
        kind=kind, effective_at=snapshot.effective_at, recorded_at=now, source=source,
        evidence_ids=evidence_ids, idempotency_key=key, payload=payload, layer=layer,
    )
    existing = {item.event_id: item for item in snapshot.events}
    existing[event.event_id] = event
    data = snapshot.model_dump()
    data.update(
        events=list(existing.values()),
        version=WorldVersionRecord(
            project_id=snapshot.project_id, world_version=snapshot.world_version,
            parent_version=snapshot.world_version - 1, recorded_at=now,
            event_ids=[event.event_id],
            artifact_revisions={item.artifact_id: item.revision for item in snapshot.artifacts},
        ),
    )
    return ProjectSnapshot.model_validate(data), event


class Workflow:
    def __init__(self, sessions: sessionmaker[Session], settings: Settings) -> None:
        self.sessions = sessions
        self.settings = settings
        self.storage = LocalArtifactStore(settings.artifact_root)

    @contextmanager
    def project(
        self, project_id: UUID, principal: Principal, *, write: bool = False,
    ) -> Iterator[PlatformStore]:
        with self.sessions.begin() as session:
            store = PlatformStore(session)
            store.ensure_access(project_id, principal, write=write)
            yield store

    def upload(
        self, project_id: UUID, principal: Principal, kind: str, filename: str, content: bytes,
    ) -> Artifact:
        return self.upload_stream(project_id, principal, kind, filename, BytesIO(content))

    def upload_stream(
        self, project_id: UUID, principal: Principal, kind: str | None, filename: str,
        stream: BinaryIO,
    ) -> Artifact:
        with self.project(project_id, principal, write=True) as store:
            project = store.get_project(project_id)
            if kind in {"GLB", "COMPUTATION_TRACE"}:
                raise invalid("This artifact type is generated by the application.", project_id)
            artifact = register_stream(
                self.storage, project_id=project_id, world_version=project.world_version,
                kind=kind, filename=filename, stream=stream, synthetic=project.synthetic,
            )
            result = store.add_artifact(artifact)
            store.audit(project_id, "ARTIFACT_REGISTERED", principal=principal,
                        world_version=project.world_version, details={"artifact_id": str(result.artifact_id)})
            return result

    def download(self, project_id: UUID, principal: Principal, artifact_id: UUID) -> tuple[Artifact, Path]:
        with self.project(project_id, principal) as store:
            artifact = store.artifact(project_id, artifact_id)
        return artifact, verified_artifact_path(self.storage, artifact)

    def queue(
        self, project_id: UUID, principal: Principal, operation: str, command: QueuedCommand,
        *, header_key: str | None = None,
    ) -> JobStatus:
        client_key = header_key or command.idempotency_key
        if client_key and (not client_key.strip() or len(client_key) > 128):
            raise invalid("The idempotency key is invalid.", project_id)
        if header_key and command.idempotency_key and header_key != command.idempotency_key:
            raise invalid("The request supplied two different idempotency keys.", project_id)
        with self.project(project_id, principal, write=True) as store:
            project = store.get_project(project_id, lock=True)
            payload = command.model_dump(mode="json", exclude={"idempotency_key"})
            if isinstance(command, ImportCommand) and not command.document_roles:
                payload.pop("document_roles")
            payload["actor"] = principal
            key = f"{operation}:{client_key or uuid4()}"
            expected = command.expected_world_version
            prior = store.job_for_key(project_id, key)
            if prior is None:
                check_version(project_id, project.world_version, expected)
                if operation == "IMPORT":
                    for artifact_id in command.artifact_ids:
                        store.artifact(project_id, artifact_id)
            job = store.enqueue(project_id, expected, operation, payload, key)
            if prior is None:
                store.audit(project_id, operation + "_QUEUED", principal=principal,
                            world_version=expected, job_id=job.job_id)
            return job

    def job(self, principal: Principal, job_id: UUID, project_id: UUID | None = None) -> JobStatus:
        with self.sessions.begin() as session:
            store = PlatformStore(session)
            job = store.job(job_id, project_id)
            try:
                store.ensure_access(job.project_id, principal)
            except PassageError as error:
                if error.status_code != 404:
                    raise
                raise PassageError(404, "NOT_FOUND", "Job was not found.",
                                   project_id=project_id) from None
            return job

    def capture(
        self, project_id: UUID, principal: Principal, command: CaptureCommand,
    ) -> ObservationProposal:
        with self.project(project_id, principal, write=True) as store:
            check_version(project_id, store.get_project(project_id).world_version, command.expected_version)
        result = self.prepare_capture(project_id, command)
        with self.project(project_id, principal, write=True) as store:
            return self.persist_capture(store, result, principal)

    def queue_capture(
        self, project_id: UUID, principal: Principal, command: CaptureCommand,
    ) -> JobStatus:
        payload = command.model_dump(mode="json") | {"actor": principal}
        key = "capture:" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
        with self.project(project_id, principal, write=True) as store:
            project = store.get_project(project_id, lock=True)
            if prior := store.job_for_key(project_id, key):
                return prior
            check_version(project_id, project.world_version, command.expected_version)
            if store.artifact(project_id, command.artifact_id).kind != "PHOTO":
                raise invalid("Observation input must be a registered photo.", project_id)
            job = store.enqueue(project_id, command.expected_version, "CAPTURE", payload, key)
            store.audit(project_id, "CAPTURE_QUEUED", principal=principal,
                        world_version=command.expected_version, job_id=job.job_id)
            return job

    def prepare_capture(self, project_id: UUID, command: CaptureCommand) -> ObservationProposal:
        from passage.intelligence.vision import calibrate_observation

        with self.sessions() as session:
            store = PlatformStore(session)
            check_version(project_id, store.get_project(project_id).world_version, command.expected_version)
            snapshot = store.snapshot(project_id, command.expected_version)
            artifact = store.artifact(project_id, command.artifact_id)
            profile_record = store.maybe_record(project_id, "capture_profile", project_id)
        if artifact.kind != "PHOTO":
            raise invalid("Observation input must be a registered photo.", project_id)
        profile = CaptureProfile.model_validate(profile_record.payload) if profile_record else None
        markers = command.calibration_markers or (profile.calibration_markers if profile else [])
        obstacle = command.obstacle_marker or (profile.obstacle_marker if profile else None)
        if len(markers) < 4:
            raise invalid("Supply at least four known calibration markers or import a capture profile.", project_id)
        entities = {entity.entity_id for entity in snapshot.entities}
        if set(command.entity_hints) - entities or (obstacle and obstacle.entity_id not in entities):
            raise invalid("Observation entity hints must belong to the selected project version.", project_id)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "capture"
            path.write_bytes(read_artifact(self.storage, artifact))
            return calibrate_observation(CaptureInput(
                project_id=project_id, world_version=snapshot.world_version, artifact=artifact,
                source_path=path, observed_at=command.observed_at, calibration_markers=markers,
                entity_hints=command.entity_hints, obstacle_marker=obstacle,
            ))
    @staticmethod
    def persist_capture(
        store: PlatformStore, result: ObservationProposal, principal: Principal,
    ) -> ObservationProposal:
        project_id = result.project_id
        check_version(project_id, store.get_project(project_id, lock=True).world_version, result.world_version)
        if prior := store.maybe_record(project_id, "observation", result.observation_id):
            return ObservationProposal.model_validate(prior.payload)
        store.put_record(project_id, result.world_version, "observation", result.observation_id,
                         result.model_dump(mode="json"))
        store.audit(project_id, "OBSERVATION_PROPOSED", principal=principal,
                    world_version=result.world_version, details={"observation_id": str(result.observation_id)})
        return result

    def correct_match(
        self, project_id: UUID, principal: Principal, match_id: UUID, command: MatchCorrectionCommand,
    ) -> JobStatus:
        with self.project(project_id, principal, write=True) as store:
            project = store.get_project(project_id, lock=True)
            record = store.record(project_id, "match", match_id)
            match = MatchReviewRecord.model_validate(record.payload)
            key = f"match-correction:{match_id}:{command.artifact_id}:{command.expected_version}"
            if prior := store.job_for_key(project_id, key):
                return prior
            check_version(project_id, project.world_version, command.expected_version)
            if match.review_status != "REJECTED" or match.replacement_job_id:
                raise invalid("Only an unresolved rejected match accepts a corrected source.", project_id)
            original = store.artifact(project_id, match.artifact_id)
            corrected = store.artifact(project_id, command.artifact_id)
            if corrected.kind != original.kind or corrected.sha256 == original.sha256:
                raise invalid("Supply a changed registered artifact of the original source type.", project_id)
            original_job = store.session.get(JobRow, match_id)
            if original_job is None or original_job.project_id != project_id or original_job.operation != "IMPORT":
                raise invalid("The original import for this match cannot be recovered.", project_id)
            previous = ImportCommand.model_validate({
                key: value for key, value in original_job.payload.items()
                if key not in {"actor", "corrects_match_id", "corrected_artifact_id"}
            })
            if original.artifact_id not in previous.artifact_ids or corrected.artifact_id in previous.artifact_ids:
                raise invalid("The corrected source must replace one artifact from the original import.", project_id)
            imported = ImportCommand(
                expected_world_version=command.expected_version, options=previous.options,
                artifact_ids=[corrected.artifact_id if item == original.artifact_id else item
                              for item in previous.artifact_ids],
                document_roles={
                    corrected.artifact_id if key == original.artifact_id else key: role
                    for key, role in previous.document_roles.items()
                },
            )
            payload = imported.model_dump(mode="json", exclude={"idempotency_key"}) | {
                "actor": principal, "corrects_match_id": str(match_id),
                "corrected_artifact_id": str(corrected.artifact_id),
            }
            job = store.enqueue(project_id, command.expected_version, "IMPORT", payload, key)
            store.audit(project_id, "MATCH_CORRECTION_QUEUED", principal=principal,
                        world_version=command.expected_version, job_id=job.job_id,
                        details={"match_id": str(match_id), "artifact_id": str(corrected.artifact_id)})
            return job

    def review(
        self, project_id: UUID, principal: Principal, command: ReviewDecisionRequest,
    ) -> ReviewDecisionResult:
        body = command.model_dump(mode="json")
        key = "review:" + hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        with self.project(project_id, principal, write=True) as store:
            project = store.get_project(project_id, lock=True)
            if prior := store.event_by_key(project_id, key):
                return ReviewDecisionResult(
                    project_id=project_id, world_version=prior.world_version, event_id=prior.event_id,
                    target_id=command.target_id, decision=command.decision,
                )
            check_version(project_id, project.world_version, command.expected_version)
            parent = store.snapshot(project_id, command.expected_version)
            snapshot = advance(parent)
            source_kind = {"OBSERVATION": "observation", "DEPENDENCY": "proof", "MATCH": "match"}[
                command.target_type
            ]
            record = store.record(project_id, source_kind, command.target_id)
            if command.target_type == "DEPENDENCY" or (
                command.target_type == "OBSERVATION" and command.decision == "APPROVED"
            ):
                check_version(project_id, record.world_version, command.expected_version)
            evidence_ids = []
            layer = "INFERRED"
            match = None
            basis_id = None
            if command.target_type == "OBSERVATION":
                proposal = ObservationProposal.model_validate(record.payload)
                obstacle = [
                    item for item in (snapshot.geometry.elements if snapshot.geometry else [])
                    if item.planning_role == "OBSTACLE" and item.entity_id in proposal.entity_candidates
                ]
                if command.decision == "APPROVED" and (
                    proposal.footprint is None or len(proposal.entity_candidates) != 1 or len(obstacle) != 1
                ):
                    raise invalid("This observation requires recapture before it can be approved.", project_id)
                proposal = proposal.model_copy(update={
                    "world_version": snapshot.world_version, "review_status": command.decision,
                })
                snapshot.observations = [item for item in snapshot.observations
                                         if item.observation_id != proposal.observation_id] + [proposal]
                artifact = store.artifact(project_id, proposal.artifact_id)
                if artifact.artifact_id not in {item.artifact_id for item in snapshot.artifacts}:
                    snapshot.artifacts.append(artifact)
                evidence_ids = [item.evidence_id for item in proposal.evidence]
                snapshot.evidence = [item for item in snapshot.evidence
                                     if item.evidence_id not in evidence_ids] + proposal.evidence
                layer = "OBSERVED"
            elif command.target_type == "DEPENDENCY":
                proof = DependencyProof.model_validate(record.payload)
                evidence_ids = [item.evidence_id for item in proof.evidence]
                basis_id = proof_basis(parent, proof)
                if store.maybe_record(project_id, "proof_basis_review", basis_id):
                    raise invalid("This modeled dependency basis already has a review decision.", project_id)
            elif command.decision == "APPROVED":
                raise invalid("Submit a corrected source with one unambiguous identity to approve this match.", project_id)
            else:
                match = MatchReviewRecord.model_validate(record.payload)
                if match.review_status != "REVIEW_REQUIRED":
                    raise invalid("This match already has a review decision.", project_id)
                artifact = store.artifact(project_id, match.artifact_id)
                if artifact.artifact_id not in {item.artifact_id for item in snapshot.artifacts}:
                    snapshot.artifacts.append(artifact)
                evidence = EvidenceReference(
                    project_id=project_id, world_version=snapshot.world_version,
                    evidence_id=uuid5(command.target_id, "reviewed-match-source"),
                    artifact_id=artifact.artifact_id, source_kind="match_review",
                    locator=WholeArtifact(), source_version=artifact.revision,
                )
                snapshot.evidence.append(evidence)
                evidence_ids = [evidence.evidence_id]
            snapshot, event = with_event(
                snapshot, kind="REVIEW_DECIDED", key=key, evidence_ids=evidence_ids,
                payload=body, source="Authenticated project review", layer=layer,
            )
            store.commit_snapshot(snapshot, event, command.expected_version)
            receipt = body | {"reviewer": principal, "event_id": str(event.event_id)}
            store.put_record(project_id, snapshot.world_version, "review", event.event_id, receipt)
            if basis_id:
                receipt["basis_id"] = str(basis_id)
                store.put_record(project_id, snapshot.world_version, "proof_review", command.target_id,
                                 receipt)
                store.put_record(project_id, snapshot.world_version, "proof_basis_review", basis_id, receipt)
            if match:
                decided = match.model_copy(update={
                    "review_status": command.decision, "review_event_id": event.event_id,
                })
                store.put_record(project_id, snapshot.world_version, "match", command.target_id,
                                 decided.model_dump(mode="json"), replace=True)
                resolve_waiting_jobs(store, project_id, "IMPORT", command.target_id, approved=False)
            elif command.target_type == "OBSERVATION":
                resolve_waiting_jobs(store, project_id, "CAPTURE", command.target_id,
                                     approved=command.decision == "APPROVED")
            store.enqueue(project_id, snapshot.world_version, "ANALYSIS",
                          {"effective_at": None, "entity_ids": []}, "analysis:review:" + str(event.event_id))
            store.audit(project_id, "REVIEW_DECIDED", principal=principal, world_version=snapshot.world_version,
                        details={"target_id": str(command.target_id), "decision": command.decision})
            return ReviewDecisionResult(
                project_id=project_id, world_version=snapshot.world_version, target_id=command.target_id,
                decision=command.decision, event_id=event.event_id,
            )

    def create_scenario(
        self, project_id: UUID, principal: Principal, command: ScenarioCommand,
    ) -> RecoveryScenario:
        with self.project(project_id, principal, write=True) as store:
            snapshot = store.snapshot(project_id, command.parent_version)
            evidence = {item.evidence_id for item in snapshot.evidence}
            if any(not item.evidence_ids or set(item.evidence_ids) - evidence for item in command.changes):
                raise invalid("Each scenario change needs evidence from its parent version.", project_id)
            scenario = RecoveryScenario(
                project_id=project_id, world_version=snapshot.world_version,
                scenario_id=uuid4(), parent_version=snapshot.world_version,
                changes=command.changes, review_status="REVIEW_REQUIRED",
            )
            store.put_record(project_id, snapshot.world_version, "scenario", scenario.scenario_id,
                             scenario.model_dump(mode="json"))
            return scenario

    def queue_scenario(
        self, project_id: UUID, principal: Principal, scenario_id: UUID, command: ScenarioRunCommand,
    ) -> JobStatus:
        with self.project(project_id, principal, write=True) as store:
            scenario = store.record(project_id, "scenario", scenario_id)
            check_version(project_id, scenario.world_version, command.expected_version)
            payload = command.model_dump(mode="json") | {"scenario_id": str(scenario_id), "actor": principal}
            key = "scenario:" + hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            return store.enqueue(project_id, scenario.world_version, "SCENARIO", payload, key)


def safe_validation(error: ValidationError, project_id: UUID) -> PassageError:
    result = invalid("The project input does not match the required format.", project_id)
    from passage.contracts.common import ValidationIssue

    result.response.details = [
        ValidationIssue(path=list(issue["loc"]), code=issue["type"])
        for issue in error.errors(include_input=False, include_context=False, include_url=False)
    ]
    return result
