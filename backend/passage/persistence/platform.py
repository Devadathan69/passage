"""Project-scoped persistence for the application and worker-owned transactions."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from passage.application.errors import PassageError
from passage.contracts.analysis import AnalysisBundle
from passage.contracts.common import ErrorResponse
from passage.contracts.evidence import Artifact, EvidenceReference
from passage.contracts.jobs import JobStatus
from passage.contracts.snapshot import ProjectSnapshot
from passage.contracts.world import Project, ProjectEvent, ProjectList, WorldVersionRecord

from .models import (
    ArtifactRow,
    AuditRow,
    JobRow,
    PlatformRecordRow,
    ProjectEventRow,
    ProjectMemberRow,
    ProjectRow,
    WorldSnapshotRow,
)

Role = Literal["viewer", "editor", "owner"]
Payload = dict[str, JsonValue]
MAX_ATTEMPTS = 3


@dataclass(frozen=True, slots=True)
class JobClaim:
    status: JobStatus
    payload: Payload
    token: UUID


@dataclass(frozen=True, slots=True)
class StoredRecord:
    project_id: UUID
    world_version: int
    kind: str
    record_id: UUID
    payload: Payload
    historical: bool
    recorded_at: datetime


def _not_found(project_id: UUID | None, message: str) -> PassageError:
    return PassageError(404, "NOT_FOUND", message, project_id=project_id)


def _conflict(project_id: UUID, message: str) -> PassageError:
    return PassageError(409, "CONFLICT", message, project_id=project_id)


def _project(row: ProjectRow) -> Project:
    return Project(
        project_id=row.id,
        world_version=row.current_version,
        name=row.name,
        timezone=row.timezone,
        model_unit=row.model_unit,
        origin=tuple(row.origin),
        synthetic=row.synthetic,
        created_at=row.created_at,
    )


def _job(row: JobRow) -> JobStatus:
    return JobStatus(
        project_id=row.project_id,
        world_version=row.world_version,
        job_id=row.id,
        operation=row.operation,
        status=row.status,
        attempt_count=row.attempt_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
        progress=row.progress,
        result_id=row.result_id,
        retry_at=row.available_at if row.status == "FAILED_RETRYABLE" else None,
        error=ErrorResponse.model_validate(row.error) if row.error is not None else None,
    )


def _stored(row: PlatformRecordRow, current_version: int) -> StoredRecord:
    return StoredRecord(
        project_id=row.project_id,
        world_version=row.world_version,
        kind=row.kind,
        record_id=row.record_id,
        payload=row.payload,
        historical=row.world_version < current_version,
        recorded_at=row.recorded_at,
    )


class PlatformStore:
    def __init__(self, session: Session) -> None:
        self.session = session

    def _project_row(self, project_id: UUID, *, lock: bool = False) -> ProjectRow:
        query = select(ProjectRow).where(ProjectRow.id == project_id)
        if lock:
            query = query.with_for_update(key_share=True)
        row = self.session.scalar(query.execution_options(populate_existing=True))
        if row is None:
            raise _not_found(project_id, "Project was not found.")
        return row

    def get_project(self, project_id: UUID, *, lock: bool = False) -> Project:
        return _project(self._project_row(project_id, lock=lock))

    def list_projects(self, principal: str | None, *, limit: int, offset: int) -> ProjectList:
        query = select(ProjectRow)
        if principal is not None:
            query = query.join(
                ProjectMemberRow, ProjectMemberRow.project_id == ProjectRow.id
            ).where(ProjectMemberRow.principal == principal)
        rows = list(
            self.session.scalars(
                query.order_by(ProjectRow.created_at.desc(), ProjectRow.id)
                .offset(offset)
                .limit(limit + 1)
            )
        )
        return ProjectList(
            projects=[_project(row) for row in rows[:limit]],
            next_offset=offset + limit if len(rows) > limit else None,
        )

    def ensure_access(
        self, project_id: UUID, principal: str | None, *, write: bool = False, owner: bool = False
    ) -> None:
        if principal is None:
            # The transport supplies None only after explicitly authorizing a local session.
            self.get_project(project_id)
            return
        member = self.session.get(ProjectMemberRow, (project_id, principal))
        if member is None:
            raise _not_found(project_id, "Project was not found.")
        if (owner and member.role != "owner") or (write and member.role == "viewer"):
            raise PassageError(
                403,
                "FORBIDDEN",
                "This project role cannot perform the operation.",
                project_id=project_id,
            )

    def grant_access(self, project_id: UUID, principal: str, role: Role) -> None:
        self.get_project(project_id, lock=True)
        if not principal or len(principal) > 128 or role not in ("viewer", "editor", "owner"):
            raise PassageError(422, "VALIDATION_ERROR", "A valid principal and role are required.")
        row = self.session.get(ProjectMemberRow, (project_id, principal))
        if row is not None and row.role == "owner" and role != "owner":
            owners = self.session.scalar(
                select(func.count())
                .select_from(ProjectMemberRow)
                .where(ProjectMemberRow.project_id == project_id, ProjectMemberRow.role == "owner")
            )
            if owners == 1:
                raise _conflict(project_id, "A project must retain an owner.")
        grant = insert(ProjectMemberRow).values(
            project_id=project_id, principal=principal, role=role
        )
        self.session.execute(
            grant.on_conflict_do_update(
                index_elements=[ProjectMemberRow.project_id, ProjectMemberRow.principal],
                set_={"role": role},
            )
        )

    @staticmethod
    def _initial_snapshot(project: Project) -> ProjectSnapshot:
        baseline = project.model_copy(update={"world_version": 0})
        return ProjectSnapshot(
            project_id=project.project_id,
            world_version=0,
            project=baseline,
            version=WorldVersionRecord(
                project_id=project.project_id, world_version=0, recorded_at=project.created_at
            ),
            effective_at=project.created_at,
        )

    def snapshot(self, project_id: UUID, world_version: int | None = None) -> ProjectSnapshot:
        project = self.get_project(project_id)
        version = project.world_version if world_version is None else world_version
        row = self.session.get(WorldSnapshotRow, (project_id, version))
        if row is not None:
            return ProjectSnapshot.model_validate(row.payload)
        if version == 0:
            return self._initial_snapshot(project)
        raise _not_found(project_id, "World version was not found.")

    def _require_stored_version(self, project_id: UUID, world_version: int) -> None:
        if world_version == 0 and self.session.get(WorldSnapshotRow, (project_id, 0)) is None:
            baseline = self.snapshot(project_id, 0)
            self.session.execute(
                insert(WorldSnapshotRow)
                .values(
                    project_id=project_id, world_version=0, payload=baseline.model_dump(mode="json")
                )
                .on_conflict_do_nothing()
            )
        if self.session.get(WorldSnapshotRow, (project_id, world_version)) is None:
            raise _not_found(project_id, "World version was not found.")

    @staticmethod
    def _validate_aliases(snapshot: ProjectSnapshot) -> None:
        attached: dict[tuple[str, str], UUID] = {}
        tags: set[str] = set()
        ids: set[UUID] = set()
        for entity in snapshot.entities:
            tag = entity.canonical_tag.casefold()
            if tag in tags or entity.entity_id in ids:
                raise _conflict(snapshot.project_id, "Canonical entities and tags must be unique.")
            tags.add(tag)
            ids.add(entity.entity_id)
            for alias in entity.aliases:
                if alias.resolution_status not in ("EXACT_MATCH", "HUMAN_REVIEWED"):
                    continue
                # Source-specific identifier normalization belongs to ingestion. IFC GlobalIds,
                # for example, are case sensitive.
                key = alias.external_system.casefold(), alias.external_id
                owner = attached.setdefault(key, entity.entity_id)
                if owner != entity.entity_id:
                    raise _conflict(
                        snapshot.project_id, "An approved alias matches two project entities."
                    )

    def _new_evidence(
        self, snapshot: ProjectSnapshot, event: ProjectEvent
    ) -> list[EvidenceReference]:
        project_id = snapshot.project_id
        artifacts = {artifact.artifact_id: artifact for artifact in snapshot.artifacts}
        evidence = {reference.evidence_id: reference for reference in snapshot.evidence}
        if len(artifacts) != len(snapshot.artifacts) or len(evidence) != len(snapshot.evidence):
            raise _conflict(project_id, "Snapshot sources must have unique identities.")
        for artifact in artifacts.values():
            registered = self.artifact(project_id, artifact.artifact_id)
            if registered != artifact:
                raise _conflict(project_id, "Snapshot artifact metadata does not match its source.")
        new_evidence = []
        for reference in evidence.values():
            artifact = artifacts.get(reference.artifact_id)
            if artifact is None or artifact.revision != reference.source_version:
                raise _conflict(
                    project_id, "Snapshot evidence must reference a registered source revision."
                )
            existing = self.session.get(
                PlatformRecordRow, (project_id, "evidence", reference.evidence_id)
            )
            if existing is None:
                new_evidence.append(reference)
            else:
                stored = {**existing.payload, "world_version": reference.world_version}
                if stored != reference.model_dump(mode="json"):
                    raise _conflict(project_id, "The source reference is already registered.")
        sources = {key for item in (*snapshot.events, event) for key in item.evidence_ids}
        for record in (
            *snapshot.facts, *snapshot.relationships, *snapshot.equipment, *snapshot.activities,
            *snapshot.order_lines, *snapshot.deliveries, *snapshot.planned_site_changes,
            *snapshot.movements, *(snapshot.geometry.elements if snapshot.geometry else []),
        ):
            sources.update(record.evidence_ids)
        sources.update(alias.evidence_id for entity in snapshot.entities for alias in entity.aliases)
        for observation in snapshot.observations:
            for reference in observation.evidence:
                sources.add(reference.evidence_id)
                registered = evidence.get(reference.evidence_id)
                if registered is not None and registered.model_dump(exclude={"world_version"}) != (
                    reference.model_dump(exclude={"world_version"})
                ):
                    raise _conflict(project_id, "An observation disagrees with its registered evidence.")
        if sources - evidence.keys():
            raise _conflict(project_id, "A versioned record refers to evidence missing from its snapshot.")
        return new_evidence

    def commit_snapshot(
        self, snapshot: ProjectSnapshot, event: ProjectEvent, expected_version: int
    ) -> ProjectSnapshot:
        project_id = snapshot.project_id
        row = self._project_row(project_id, lock=True)
        if event.project_id != project_id or event.layer == "HYPOTHETICAL":
            raise PassageError(
                422, "VALIDATION_ERROR", "This event cannot change the project world."
            )
        if len(event.idempotency_key) > 256:
            raise PassageError(422, "VALIDATION_ERROR", "The idempotency key is too long.")
        old_event = self.event_by_key(project_id, event.idempotency_key)
        if old_event is not None:
            request_fields = {"kind", "layer", "payload", "source", "effective_at", "evidence_ids"}
            if old_event.model_dump(include=request_fields) != event.model_dump(include=request_fields):
                raise _conflict(
                    project_id, "The event key was already used for a different change."
                )
            return self.snapshot(project_id, old_event.world_version)
        if row.current_version != expected_version:
            raise _conflict(project_id, "The project changed. Reload its current world version.")
        if self.session.get(ProjectEventRow, (project_id, event.event_id)) is not None:
            raise _conflict(project_id, "The project event ID already exists.")
        new_version = expected_version + 1
        if (snapshot.world_version, event.world_version, event.sequence) != (new_version,) * 3:
            raise _conflict(
                project_id, "Event and snapshot must advance the project by one version."
            )

        self._require_stored_version(project_id, expected_version)
        previous = self.snapshot(project_id, expected_version)
        version = snapshot.version.model_copy(
            update={
                "parent_version": expected_version,
                "recorded_at": event.recorded_at,
                "event_ids": [event.event_id],
                "artifact_revisions": {
                    artifact.artifact_id: artifact.revision for artifact in snapshot.artifacts
                },
            }
        )
        candidate = snapshot.model_copy(
            update={
                "project": _project(row).model_copy(update={"world_version": new_version}),
                "version": version,
                "events": [*previous.events, event],
            }
        )
        published = ProjectSnapshot.model_validate(candidate.model_dump(mode="json"))
        self._validate_aliases(published)
        new_evidence = self._new_evidence(published, event)
        self.session.add(
            WorldSnapshotRow(
                project_id=project_id,
                world_version=new_version,
                payload=published.model_dump(mode="json"),
            )
        )
        self.session.flush()
        self.session.add(
            ProjectEventRow(
                project_id=project_id,
                event_id=event.event_id,
                world_version=new_version,
                idempotency_key=event.idempotency_key,
                payload=event.model_dump(mode="json"),
            )
        )
        row.current_version = new_version
        self.session.flush()
        for reference in new_evidence:
            self.put_record(
                project_id,
                reference.world_version,
                "evidence",
                reference.evidence_id,
                reference.model_dump(mode="json"),
            )
        return published

    def event_by_key(self, project_id: UUID, key: str) -> ProjectEvent | None:
        row = self.session.scalar(
            select(ProjectEventRow).where(
                ProjectEventRow.project_id == project_id, ProjectEventRow.idempotency_key == key
            )
        )
        return ProjectEvent.model_validate(row.payload) if row is not None else None

    def list_events(self, project_id: UUID) -> list[ProjectEvent]:
        query = (
            select(ProjectEventRow)
            .where(ProjectEventRow.project_id == project_id)
            .order_by(ProjectEventRow.world_version)
        )
        return [ProjectEvent.model_validate(row.payload) for row in self.session.scalars(query)]

    def add_artifact(self, artifact: Artifact) -> Artifact:
        artifact = Artifact.model_validate(artifact.model_dump(mode="json"))
        project = self.get_project(artifact.project_id)
        # A derived artifact can be registered within the same transaction as the next version.
        if artifact.world_version > project.world_version + 1:
            raise _conflict(artifact.project_id, "The artifact references a future world version.")
        if artifact.derived_from_artifact_id is not None:
            self.artifact(artifact.project_id, artifact.derived_from_artifact_id)
        payload = artifact.model_dump(mode="json")
        self.session.execute(
            insert(ArtifactRow)
            .values(
                project_id=artifact.project_id, artifact_id=artifact.artifact_id, payload=payload
            )
            .on_conflict_do_nothing()
        )
        stored = self.artifact(artifact.project_id, artifact.artifact_id)
        if stored != artifact:
            raise _conflict(artifact.project_id, "Artifact metadata is immutable.")
        return stored

    def artifact(self, project_id: UUID, artifact_id: UUID) -> Artifact:
        row = self.session.get(ArtifactRow, (project_id, artifact_id))
        if row is None:
            raise _not_found(project_id, "Artifact was not found.")
        return Artifact.model_validate(row.payload)

    def list_artifacts(self, project_id: UUID, *, limit: int, offset: int) -> list[Artifact]:
        rows = self.session.scalars(select(ArtifactRow).where(
            ArtifactRow.project_id == project_id,
        ).order_by(ArtifactRow.payload["uploaded_at"].as_string().desc(), ArtifactRow.artifact_id)
            .limit(limit).offset(offset))
        return [Artifact.model_validate(row.payload) for row in rows]

    def list_jobs(self, project_id: UUID, *, limit: int, offset: int) -> list[JobStatus]:
        rows = self.session.scalars(select(JobRow).where(
            JobRow.project_id == project_id,
        ).order_by(JobRow.created_at.desc(), JobRow.id).limit(limit).offset(offset))
        return [_job(row) for row in rows]

    def enqueue(
        self, project_id: UUID, world_version: int, operation: str, payload: Payload, key: str
    ) -> JobStatus:
        if not key.strip() or len(key) > 256 or not operation or len(operation) > 80:
            raise PassageError(422, "VALIDATION_ERROR", "Invalid job operation or idempotency key.")
        self._require_stored_version(project_id, world_version)
        now = datetime.now(UTC)
        statement = insert(JobRow).values(
            id=uuid4(),
            project_id=project_id,
            world_version=world_version,
            operation=operation,
            payload=payload,
            idempotency_key=key,
            status="QUEUED",
            attempt_count=0,
            created_at=now,
            updated_at=now,
            available_at=now,
            progress=0,
        )
        self.session.execute(statement.on_conflict_do_nothing(constraint="uq_jobs_key"))
        row = self.session.scalars(
            select(JobRow).where(JobRow.project_id == project_id, JobRow.idempotency_key == key)
        ).one()
        if (row.world_version, row.operation, row.payload) != (world_version, operation, payload):
            raise _conflict(project_id, "The job key was already used for a different request.")
        return _job(row)

    def job_for_key(self, project_id: UUID, key: str) -> JobStatus | None:
        row = self.session.scalar(
            select(JobRow).where(JobRow.project_id == project_id, JobRow.idempotency_key == key)
        )
        return _job(row) if row is not None else None

    def job(self, job_id: UUID, project_id: UUID | None = None) -> JobStatus:
        row = self.session.get(JobRow, job_id)
        if row is None or (project_id is not None and row.project_id != project_id):
            raise _not_found(project_id, "Job was not found.")
        return _job(row)

    def claim(self, *, lease_seconds: float = 120, now: datetime | None = None) -> JobClaim | None:
        if lease_seconds <= 0:
            raise ValueError("A job lease must have a positive duration.")
        now = now or datetime.now(UTC)
        query = (
            select(JobRow)
            .where(
                or_(
                    and_(
                        JobRow.status.in_(("QUEUED", "FAILED_RETRYABLE")),
                        JobRow.available_at <= now,
                    ),
                    and_(JobRow.status == "RUNNING", JobRow.lease_until <= now),
                )
            )
            .order_by(JobRow.available_at, JobRow.created_at, JobRow.id)
            .limit(1)
            .with_for_update(skip_locked=True)
            .execution_options(populate_existing=True)
        )
        while (row := self.session.scalar(query)) is not None:
            if row.attempt_count >= MAX_ATTEMPTS:
                self._close_job(
                    row,
                    status="FAILED_FINAL",
                    now=now,
                    error=ErrorResponse(
                        code="UNAVAILABLE",
                        message="The worker lease expired after the final attempt.",
                        project_id=row.project_id,
                        world_version=row.world_version,
                        operation=row.operation,
                    ),
                )
                continue
            token = uuid4()
            row.status = "RUNNING"
            row.lease_token = token
            row.lease_until = now + timedelta(seconds=lease_seconds)
            row.attempt_count += 1
            row.progress = 0
            row.updated_at = now
            row.error = None
            self.audit(
                row.project_id,
                "job.claim",
                world_version=row.world_version,
                job_id=row.id,
                details={"attempt": row.attempt_count, "operation": row.operation},
            )
            self.session.flush()
            return JobClaim(_job(row), row.payload, token)
        return None

    def assert_lease(self, job_id: UUID, token: UUID, *, now: datetime | None = None) -> JobRow:
        """Fence the worker before starting a short transaction that publishes its result."""
        # Read the clock after obtaining a lock. Another worker may have owned the row while waiting.
        row = self.session.scalar(
            select(JobRow)
            .where(JobRow.id == job_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise _not_found(None, "Job was not found.")
        now = now or datetime.now(UTC)
        if (
            row.status != "RUNNING"
            or row.lease_token != token
            or row.lease_until is None
            or row.lease_until <= now
        ):
            raise _conflict(row.project_id, "The worker no longer owns this job lease.")
        return row

    def refresh_lease(
        self,
        job_id: UUID,
        token: UUID,
        *,
        lease_seconds: float = 120,
        progress: float | None = None,
        now: datetime | None = None,
    ) -> JobStatus:
        if lease_seconds <= 0 or (progress is not None and not 0 <= progress <= 1):
            raise ValueError("Invalid job progress or lease duration.")
        row = self.assert_lease(job_id, token, now=now)
        now = now or datetime.now(UTC)
        row.updated_at = now
        row.lease_until = now + timedelta(seconds=lease_seconds)
        if progress is not None:
            row.progress = progress
        self.session.flush()
        return _job(row)

    def _close_job(
        self,
        row: JobRow,
        *,
        status: str,
        now: datetime,
        result_id: UUID | None = None,
        error: ErrorResponse | None = None,
    ) -> JobStatus:
        row.status = status
        row.result_id = result_id
        row.error = error.model_dump(mode="json") if error is not None else None
        row.lease_token = None
        row.lease_until = None
        if status in ("SUCCEEDED", "WAITING_FOR_REVIEW"):
            row.progress = 1
        duration_ms = max(0.0, (now - row.created_at).total_seconds() * 1000)
        row.updated_at = now
        self.audit(
            row.project_id,
            "job." + status.lower(),
            world_version=row.world_version,
            job_id=row.id,
            duration_ms=duration_ms,
            details={"attempt": row.attempt_count, "operation": row.operation},
        )
        self.session.flush()
        return _job(row)

    def finish(
        self,
        job_id: UUID,
        token: UUID,
        result_id: UUID | None = None,
        *,
        waiting_for_review: bool = False,
        now: datetime | None = None,
    ) -> JobStatus:
        row = self.assert_lease(job_id, token, now=now)
        return self._close_job(
            row,
            status="WAITING_FOR_REVIEW" if waiting_for_review else "SUCCEEDED",
            now=now or datetime.now(UTC),
            result_id=result_id,
        )

    def fail(
        self,
        job_id: UUID,
        token: UUID,
        error: ErrorResponse,
        *,
        retryable: bool = False,
        now: datetime | None = None,
    ) -> JobStatus:
        row = self.assert_lease(job_id, token, now=now)
        now = now or datetime.now(UTC)
        status = "FAILED_FINAL"
        if retryable and row.attempt_count < MAX_ATTEMPTS:
            status = "FAILED_RETRYABLE"
            row.available_at = now + timedelta(seconds=2**row.attempt_count)
        return self._close_job(row, status=status, now=now, error=error)

    def put_record(
        self,
        project_id: UUID,
        world_version: int,
        kind: str,
        record_id: UUID,
        payload: Payload,
        *,
        replace: bool = False,
    ) -> StoredRecord:
        if not kind or len(kind) > 40:
            raise ValueError("Invalid persistent record kind.")
        self._require_stored_version(project_id, world_version)
        statement = insert(PlatformRecordRow).values(
            project_id=project_id,
            world_version=world_version,
            kind=kind,
            record_id=record_id,
            payload=payload,
            recorded_at=datetime.now(UTC),
        )
        self.session.execute(statement.on_conflict_do_nothing())
        query = select(PlatformRecordRow).where(
            PlatformRecordRow.project_id == project_id,
            PlatformRecordRow.kind == kind,
            PlatformRecordRow.record_id == record_id,
        )
        if replace:
            query = query.with_for_update()
        row = self.session.scalars(query.execution_options(populate_existing=True)).one()
        if row.world_version > world_version or (
            not replace and (row.world_version != world_version or row.payload != payload)
        ):
            raise _conflict(project_id, "The result ID is already associated with another record.")
        if replace and (row.world_version != world_version or row.payload != payload):
            row.world_version = world_version
            row.payload = payload
            row.recorded_at = datetime.now(UTC)
            self.session.flush()
        return _stored(row, self.get_project(project_id).world_version)

    def maybe_record(self, project_id: UUID, kind: str, record_id: UUID) -> StoredRecord | None:
        row = self.session.get(PlatformRecordRow, (project_id, kind, record_id))
        return _stored(row, self.get_project(project_id).world_version) if row is not None else None

    def record(self, project_id: UUID, kind: str, record_id: UUID) -> StoredRecord:
        record = self.maybe_record(project_id, kind, record_id)
        if record is None:
            raise _not_found(project_id, "Record was not found.")
        return record

    def list_records(
        self, project_id: UUID, kind: str, *, world_version: int | None = None, limit: int = 100,
        offset: int = 0,
    ) -> list[StoredRecord]:
        current_version = self.get_project(project_id).world_version
        query = select(PlatformRecordRow).where(
            PlatformRecordRow.project_id == project_id,
            PlatformRecordRow.kind == kind,
        )
        if world_version is not None:
            query = query.where(PlatformRecordRow.world_version == world_version)
        query = query.order_by(
            PlatformRecordRow.world_version.desc(),
            PlatformRecordRow.recorded_at.desc(),
            PlatformRecordRow.record_id,
        ).limit(limit).offset(offset)
        return [_stored(row, current_version) for row in self.session.scalars(query)]

    def save_analysis(self, bundle: AnalysisBundle) -> AnalysisBundle:
        # The engine uses a reproducible input-derived run ID. Preserve the first result on rerun,
        # including the latency measured for that execution.
        project_id, version = bundle.project_id, bundle.world_version
        self.get_project(project_id, lock=True)
        prior = self.maybe_record(project_id, "analysis", bundle.run_id)
        if prior is not None:
            if prior.world_version != version:
                raise _conflict(project_id, "Analysis belongs to another world version.")
            return AnalysisBundle.model_validate(prior.payload)

        findings = []
        for finding in bundle.finding_records:
            self._check_result_scope(finding.project_id, finding.world_version, project_id, version)
            stored = self.maybe_record(project_id, "finding", finding.finding_id)
            if stored is None:
                stored = self.put_record(
                    project_id,
                    version,
                    "finding",
                    finding.finding_id,
                    finding.model_dump(mode="json"),
                )
            findings.append(type(finding).model_validate(stored.payload))

        discovery = bundle.discovery
        if discovery is not None:
            self._check_result_scope(
                discovery.project_id, discovery.world_version, project_id, version
            )
            proofs = []
            for proof in discovery.proofs:
                self._check_result_scope(proof.project_id, proof.world_version, project_id, version)
                stored = self.maybe_record(project_id, "proof", proof.proof_id)
                if stored is None:
                    stored = self.put_record(
                        project_id, version, "proof", proof.proof_id, proof.model_dump(mode="json")
                    )
                proofs.append(type(proof).model_validate(stored.payload))
            discovery = discovery.model_copy(update={"proofs": proofs})
        bundle = bundle.model_copy(update={"finding_records": findings, "discovery": discovery})
        self.put_record(
            project_id, version, "analysis", bundle.run_id, bundle.model_dump(mode="json")
        )
        return bundle

    @staticmethod
    def _check_result_scope(
        result_project: UUID, result_version: int, project_id: UUID, version: int
    ) -> None:
        if (result_project, result_version) != (project_id, version):
            raise _conflict(project_id, "The result belongs to a different project snapshot.")

    def analysis(self, project_id: UUID, run_id: UUID) -> AnalysisBundle:
        return AnalysisBundle.model_validate(self.record(project_id, "analysis", run_id).payload)

    def audit(
        self,
        project_id: UUID,
        action: str,
        *,
        principal: str | None = None,
        world_version: int | None = None,
        job_id: UUID | None = None,
        duration_ms: float | None = None,
        details: Payload | None = None,
    ) -> None:
        self.session.add(
            AuditRow(
                project_id=project_id,
                action=action,
                principal=principal,
                world_version=world_version,
                job_id=job_id,
                recorded_at=datetime.now(UTC),
                duration_ms=duration_ms,
                details=details if details is not None else {},
            )
        )

    def metrics(self, project_id: UUID) -> Payload:
        self.get_project(project_id)
        statuses = self.session.execute(
            select(JobRow.status, func.count())
            .where(JobRow.project_id == project_id)
            .group_by(JobRow.status)
        )
        actions = self.session.execute(
            select(AuditRow.action, func.count(), func.avg(AuditRow.duration_ms))
            .where(AuditRow.project_id == project_id)
            .group_by(AuditRow.action)
        )
        details = AuditRow.details
        provider = details["provider"].as_string()
        model = details["model_id"].as_string()
        usage = self.session.execute(
            select(provider, model, func.count(), func.sum(details["input_tokens"].as_integer()),
                   func.sum(details["output_tokens"].as_integer()))
            .where(AuditRow.project_id == project_id, AuditRow.action == "MODEL_EXTRACTION")
            .group_by(provider, model)
        )
        return {
            "project_id": str(project_id),
            "jobs": dict(statuses.tuples().all()),
            "provider_usage": [
                {"provider": name, "model_id": model_id, "requests": count,
                 "input_tokens": inputs, "output_tokens": outputs, "estimated_cost_usd": None}
                for name, model_id, count, inputs, outputs in usage
            ],
            "actions": {
                action: {"count": count, "avg_duration_ms": mean} for action, count, mean in actions
            },
        }
