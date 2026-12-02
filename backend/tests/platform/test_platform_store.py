import os
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import sessionmaker

from passage.application.errors import PassageError
from passage.application.projects import ProjectService
from passage.contracts.analysis import AnalysisBundle
from passage.contracts.common import ErrorResponse
from passage.contracts.evidence import Artifact, EvidenceReference, TextSpan, WholeArtifact
from passage.contracts.geometry import ObservationProposal
from passage.contracts.world import (
    CanonicalEntity,
    EntityAlias,
    ProjectCreate,
    ProjectEvent,
)
from passage.persistence.database import make_engine
from passage.persistence.platform import PlatformStore
from passage.settings import Settings

pytestmark = pytest.mark.postgres


@pytest.fixture(scope="module")
def sessions():
    test_url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not test_url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    with pytest.MonkeyPatch.context() as env:
        env.setenv("PASSAGE_DATABASE_URL", test_url)
        config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
        command.upgrade(config, "head")
        command.check(config)

    engine = make_engine(Settings(database_url=test_url))
    try:
        yield sessionmaker(engine)
    finally:
        engine.dispose()


def create_project(sessions):
    return ProjectService(sessions).create_project(ProjectCreate(name="Persistence test"))


def advance(snapshot, key):
    world_version = snapshot.world_version + 1
    version = snapshot.version.model_copy(update={"world_version": world_version})
    project = snapshot.project.model_copy(update={"world_version": world_version})
    candidate = snapshot.model_copy(
        update={"version": version, "world_version": world_version, "project": project}
    )
    event = ProjectEvent(
        project_id=snapshot.project_id,
        world_version=world_version,
        event_id=uuid4(),
        sequence=world_version,
        kind="ETA_REVISED",
        effective_at=snapshot.effective_at,
        recorded_at=snapshot.effective_at,
        source="Synthetic test",
        layer="PLANNED",
        payload={"arrival": "2026-12-19"},
        idempotency_key=key,
    )
    return candidate, event


def test_project_scope_snapshot_and_preserved_evidence(sessions):
    project = create_project(sessions)
    other_project = create_project(sessions)
    project_id = project.project_id
    viewer = str(uuid4())
    owner = str(uuid4())
    with sessions.begin() as session:
        store = PlatformStore(session)
        store.grant_access(project_id, owner, "owner")
        store.grant_access(project_id, viewer, "viewer")
        store.ensure_access(project_id, viewer)
        with pytest.raises(PassageError) as read_only:
            store.ensure_access(project_id, viewer, write=True)
        assert read_only.value.status_code == 403
        with pytest.raises(PassageError) as hidden:
            store.ensure_access(other_project.project_id, viewer)
        assert hidden.value.status_code == 404
        assert store.list_projects(viewer, limit=20, offset=0).projects == [project]
        assert store.snapshot(project_id).project == project

        artifact = Artifact(
            project_id=project_id,
            world_version=0,
            artifact_id=uuid4(),
            kind="EMAIL",
            file_name="fixture.eml",
            sha256="a" * 64,
            mime_type="message/rfc822",
            size_bytes=20,
            source="Synthetic test",
            revision=1,
            uploaded_at=project.created_at,
            synthetic=True,
        )
        assert store.add_artifact(artifact) == artifact
        evidence = EvidenceReference(
            project_id=project_id,
            world_version=1,
            evidence_id=uuid4(),
            artifact_id=artifact.artifact_id,
            source_kind="test",
            locator=WholeArtifact(),
            source_version=1,
        )
        snapshot, event = advance(store.snapshot(project_id), "one")
        snapshot.artifacts.append(artifact)
        snapshot.evidence.append(evidence)
        event.evidence_ids.append(evidence.evidence_id)
        written = store.commit_snapshot(snapshot, event, expected_version=0)
        assert written.version.event_ids == [event.event_id]
        assert written.version.artifact_revisions == {artifact.artifact_id: 1}

    with sessions.begin() as session:
        store = PlatformStore(session)
        assert store.snapshot(project_id, 0).events == []
        assert store.snapshot(project_id) == written
        assert store.artifact(project_id, artifact.artifact_id) == artifact
        with pytest.raises(PassageError) as wrong_project:
            store.artifact(other_project.project_id, artifact.artifact_id)
        assert wrong_project.value.status_code == 404
        assert store.event_by_key(project_id, "one") == event
        assert store.commit_snapshot(snapshot, event, expected_version=0) == written
        assert store.list_events(project_id) == [event]
        assert not store.record(project_id, "evidence", evidence.evidence_id).historical
        with pytest.raises(PassageError) as stale:
            store.commit_snapshot(snapshot, event.model_copy(update={"idempotency_key": "two"}), 0)
        assert stale.value.status_code == 409
        with pytest.raises(PassageError) as reused:
            store.commit_snapshot(
                snapshot, event.model_copy(update={"payload": {"changed": True}}), 0
            )
        assert reused.value.status_code == 409

        revised, next_event = advance(written, "additional")
        overwritten = revised.model_copy(update={"evidence": []})
        with pytest.raises(PassageError, match="evidence missing"):
            store.commit_snapshot(overwritten, next_event, 1)
        mismatched = evidence.model_copy(update={"locator": TextSpan(type="text_span", start=0, end=1)})
        proposal = ObservationProposal(
            project_id=project_id, world_version=2, observation_id=uuid4(),
            artifact_id=artifact.artifact_id, recorded_at=event.recorded_at, observed_at=event.effective_at,
            entity_candidates=[], review_status="REJECTED", evidence=[mismatched],
        )
        revised.observations.append(proposal)
        with pytest.raises(PassageError, match="disagrees"):
            store.commit_snapshot(revised, next_event, 1)
        assert store.get_project(project_id).world_version == 1


def test_conflicting_aliases_do_not_publish(sessions):
    project = create_project(sessions)
    with pytest.raises(PassageError) as conflict, sessions.begin() as session:
        store = PlatformStore(session)
        candidate, event = advance(store.snapshot(project.project_id), "one")
        alias = EntityAlias(
            external_system="procurement",
            external_id="PO-1",
            evidence_id=uuid4(),
            resolution_status="EXACT_MATCH",
        )
        for tag in ("A", "B"):
            candidate.entities.append(
                CanonicalEntity(
                    project_id=project.project_id,
                    world_version=1,
                    entity_id=uuid4(),
                    type="ASSET",
                    display_name=tag,
                    canonical_tag=tag,
                    lifecycle_status="ACTIVE",
                    aliases=[alias],
                )
            )
        store.commit_snapshot(candidate, event, expected_version=0)
    assert conflict.value.status_code == 409
    with sessions() as session:
        store = PlatformStore(session)
        assert store.get_project(project.project_id).world_version == 0
        assert store.list_events(project.project_id) == []


def test_job_recovers_and_keeps_original_result_version(sessions):
    project_id = create_project(sessions).project_id
    payload = {"scope": "full"}
    with sessions.begin() as session:
        store = PlatformStore(session)
        queued = store.enqueue(project_id, 0, "analyze", payload, "one")
        assert store.enqueue(project_id, 0, "analyze", payload, "one") == queued
        assert store.job_for_key(project_id, "one") == queued
        with pytest.raises(PassageError) as reused:
            store.enqueue(project_id, 0, "analyze", {"scope": "different"}, "one")
        assert reused.value.status_code == 409

    now = queued.created_at + timedelta(seconds=1)
    with sessions.begin() as session:
        first = PlatformStore(session).claim(now=now, lease_seconds=1)
        assert first.status.attempt_count == 1
        with sessions.begin() as concurrent_session:
            assert PlatformStore(concurrent_session).claim(now=now) is None

    after_expiry = now + timedelta(seconds=2)
    with sessions.begin() as session:
        store = PlatformStore(session)
        second = store.claim(now=after_expiry)
        assert second.status.job_id == first.status.job_id
        assert second.status.attempt_count == 2
        assert second.token != first.token
        with pytest.raises(PassageError) as fenced:
            store.finish(queued.job_id, first.token, now=after_expiry)
        assert fenced.value.status_code == 409
        failure = store.fail(
            queued.job_id,
            second.token,
            ErrorResponse(code="UNAVAILABLE", message="Temporary test failure."),
            retryable=True,
            now=after_expiry,
        )
        assert failure.status == "FAILED_RETRYABLE"

    with sessions.begin() as session:
        store = PlatformStore(session)
        assert store.claim(now=failure.retry_at - timedelta(seconds=1)) is None
        last = store.claim(now=failure.retry_at)
        assert last.status.attempt_count == 3
        current = store.snapshot(project_id)
        next_snapshot, event = advance(current, "version-one")
        store.commit_snapshot(next_snapshot, event, expected_version=0)
        bundle = AnalysisBundle(
            project_id=project_id,
            world_version=0,
            run_id=uuid4(),
            status="COMPLETE",
            summary="Analysis against an older version.",
            limitations=[],
        )
        store.assert_lease(queued.job_id, last.token, now=failure.retry_at)
        store.save_analysis(bundle)
        store.finish(queued.job_id, last.token, bundle.run_id, now=failure.retry_at)

    with sessions() as session:
        store = PlatformStore(session)
        finished = store.job(queued.job_id, project_id)
        assert finished.status == "SUCCEEDED"
        assert finished.world_version == 0
        assert finished.result_id == bundle.run_id
        assert store.analysis(project_id, bundle.run_id) == bundle
        assert store.record(project_id, "analysis", bundle.run_id).historical
        assert store.metrics(project_id)["jobs"] == {"SUCCEEDED": 1}


def test_final_expired_lease_does_not_retry_indefinitely(sessions):
    project_id = create_project(sessions).project_id
    with sessions.begin() as session:
        queued = PlatformStore(session).enqueue(project_id, 0, "analyze", {}, "exhaust")
    start = queued.created_at + timedelta(seconds=1)
    for count in (1, 2, 3):
        with sessions.begin() as session:
            claim = PlatformStore(session).claim(
                now=start + timedelta(seconds=count), lease_seconds=1
            )
            assert claim.status.attempt_count == count
    with sessions.begin() as session:
        store = PlatformStore(session)
        assert store.claim(now=start + timedelta(seconds=4)) is None
        failed = store.job(queued.job_id, project_id)
        assert failed.status == "FAILED_FINAL"
        assert failed.error.code == "UNAVAILABLE"
        assert failed.attempt_count == 3


def test_publish_requires_evidence_for_each_alias(sessions):
    project = create_project(sessions)
    with sessions.begin() as session:
        store = PlatformStore(session)
        candidate, event = advance(store.snapshot(project.project_id), "missing-alias-evidence")
        candidate.entities.append(CanonicalEntity(
            project_id=project.project_id, world_version=candidate.world_version,
            entity_id=uuid4(), type="ASSET", canonical_tag="UPS-ALIAS-TEST",
            display_name="Fixture UPS", lifecycle_status="ACTIVE",
            aliases=[EntityAlias(external_system="IFC", external_id="fixture-id",
                                 evidence_id=uuid4(), resolution_status="EXACT_MATCH")],
        ))
        with pytest.raises(PassageError, match="evidence missing"):
            store.commit_snapshot(candidate, event, 0)
        assert store.get_project(project.project_id).world_version == 0
