import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import cv2
import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

from benchmarks.atlas import ATLAS, atlas_model
from benchmarks.capture import marker_image, markers
from passage.api.main import create_app
from passage.application.commands import CaptureCommand, ImportCommand, UpdateEventCommand
from passage.application.jobs import run_one
from passage.contracts.analysis import ScenarioChange
from passage.persistence.database import make_engine
from passage.settings import Settings

pytestmark = pytest.mark.postgres
PRINCIPAL = "synthetic-review-test"
TOKEN = "synthetic-local-token-for-review-tests"


@pytest.fixture(scope="module")
def database():
    url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    schema = f"review_test_{uuid4().hex}"
    engine = make_engine(Settings(database_url=url))
    with engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    scoped = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        with pytest.MonkeyPatch.context() as env:
            env.setenv("PASSAGE_DATABASE_URL", scoped.render_as_string(hide_password=False))
            command.upgrade(Config(str(Path(__file__).resolve().parents[2] / "alembic.ini")), "head")
        yield scoped.render_as_string(hide_password=False)
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        engine.dispose()


@pytest.fixture
def atlas(database, tmp_path):
    settings = Settings(
        database_url=database, artifact_root=tmp_path, model_provider="disabled",
        principal_tokens={PRINCIPAL: TOKEN},
    )
    with TestClient(create_app(settings), headers={"Authorization": f"Bearer {TOKEN}"}) as client:
        pid = client.post("/api/v1/projects", json={"name": "Synthetic Atlas review"}).json()["project_id"]
        project_id = UUID(pid)
        workflow = client.app.state.workflow
        fixture, _, config = atlas_model()
        template = fixture.snapshot.model_copy(update={"geometry": None})
        paths = {path.name: path for path in ATLAS.glob("*/*") if path.is_file()}
        bindings = {}
        for original in template.artifacts:
            artifact = workflow.upload(
                project_id, PRINCIPAL, original.kind, original.file_name,
                paths[original.file_name].read_bytes(),
            )
            bindings[str(original.artifact_id)] = str(artifact.artifact_id)
        source = workflow.upload(
            project_id, PRINCIPAL, "DOCUMENT", "baseline.json", template.model_dump_json().encode(),
        )
        job = workflow.queue(project_id, PRINCIPAL, "IMPORT", ImportCommand(
            expected_world_version=0,
            artifact_ids=[UUID(bindings[str(artifact.artifact_id)])
                          for artifact in template.artifacts if artifact.kind == "IFC"],
            options={
                "baseline_artifact_id": str(source.artifact_id), "artifact_bindings": bindings,
                "storey_global_id": config["storey_global_id"], "declared_complete_storey": True,
            },
        ))
        assert run_one(workflow)
        finished = workflow.job(PRINCIPAL, job.job_id, project_id)
        assert finished.status == "SUCCEEDED", finished.error
        yield client, workflow, project_id


def review(client, pid, target, target_type, decision, version):
    response = client.post(f"/api/v1/projects/{pid}/reviews", json={
        "target_id": str(target), "target_type": target_type, "decision": decision,
        "reason": "Synthetic review fixture", "expected_version": version,
    })
    assert response.status_code == 201, response.text
    return response.json()


def import_revised_email(workflow, pid, content, version):
    source = workflow.upload(pid, PRINCIPAL, "EMAIL", "supplier-eta-revised.eml", content)
    job = workflow.queue(pid, PRINCIPAL, "IMPORT", ImportCommand(
        expected_world_version=version, artifact_ids=[source.artifact_id],
    ))
    assert run_one(workflow)
    return source, workflow.job(PRINCIPAL, job.job_id, pid)


@pytest.mark.parametrize("decision", ["APPROVED", "REJECTED"])
def test_dependency_review_follows_basis_and_reschedule_stamps_sources(atlas, decision):
    client, workflow, pid = atlas
    _, incoming = import_revised_email(
        workflow, pid, (ATLAS / "sources/supplier-eta-revised.eml").read_bytes(), 1,
    )
    assert incoming.status == "SUCCEEDED", incoming.error
    with workflow.project(pid, PRINCIPAL) as store:
        original = store.analysis(pid, incoming.result_id)
    proof, = original.discovery.proofs
    assert original.impact.status == "INFEASIBLE_IN_MODEL"
    receipt = review(client, pid, proof.proof_id, "DEPENDENCY", decision, 2)
    assert run_one(workflow)
    with workflow.project(pid, PRINCIPAL) as store:
        analysis_job = store.job_for_key(pid, "analysis:review:" + receipt["event_id"])
        assert analysis_job.status == "SUCCEEDED", analysis_job.error
        current = store.analysis(pid, analysis_job.result_id)
        snapshot = store.snapshot(pid)
    reviewed, = current.discovery.proofs
    assert reviewed.proof_id != proof.proof_id
    assert reviewed.review_status == decision
    assert any(item.category == "SPATIAL" for item in current.finding_records)
    if decision == "APPROVED":
        approved, = current.discovery.proposed_relationships
        assert approved.review_status == "APPROVED"
        assert current.impact.status == "INFEASIBLE_IN_MODEL"
    else:
        assert reviewed.status == "REJECTED"
        repeated = client.post(f"/api/v1/projects/{pid}/reviews", json={
            "target_id": str(reviewed.proof_id), "target_type": "DEPENDENCY",
            "decision": "APPROVED", "reason": "Synthetic repeated decision", "expected_version": 3,
        })
        assert repeated.status_code == 422, repeated.text
        assert current.discovery.proposed_relationships == []
        assert current.impact.status == "FEASIBLE_IN_MODEL"
        assert all(
            proof.relationship_id not in item.propagation_relationship_ids
            for item in current.impact.schedule
        )
        assert any("Modeled access findings still apply" in item for item in current.limitations)

    site = snapshot.planned_site_changes[0]
    activity = next(item for item in snapshot.activities if item.activity_id == site.activity_id)
    source = next(item for item in snapshot.evidence
                  if item.evidence_id not in {*activity.evidence_ids, *site.evidence_ids})
    new_start = activity.planned.start + timedelta(days=1)
    job = workflow.queue(pid, PRINCIPAL, "UPDATE", UpdateEventCommand(
        expected_world_version=3, change=ScenarioChange(
            entity_id=activity.activity_id, kind="RESCHEDULE_ACTIVITY",
            parameters={"start": new_start.isoformat()}, evidence_ids=[source.evidence_id],
        ),
    ))
    assert run_one(workflow)
    finished = workflow.job(PRINCIPAL, job.job_id, pid)
    assert finished.status == "SUCCEEDED", finished.error
    with workflow.project(pid, PRINCIPAL) as store:
        updated = store.snapshot(pid)
        post_change = store.analysis(pid, finished.result_id)
    new_proof, = post_change.discovery.proofs
    assert new_proof.review_status == "REVIEW_REQUIRED"
    assert new_proof.after.effective_at == site.effective_at + timedelta(days=1)
    updated_activity = next(item for item in updated.activities if item.activity_id == activity.activity_id)
    updated_site = updated.planned_site_changes[0]
    assert updated_activity.world_version == updated_site.world_version == updated.world_version == 4
    assert updated_activity.planned.start == new_start
    assert source.evidence_id in updated_activity.evidence_ids
    assert source.evidence_id in updated_site.evidence_ids


def test_capture_job_and_rest_use_one_proposal_and_review_state(atlas):
    client, workflow, pid = atlas
    with workflow.project(pid, PRINCIPAL) as store:
        snapshot = store.snapshot(pid)
    crate = next(item for item in snapshot.entities if item.canonical_tag == "CRATE-01")
    marker_list = markers()
    image = np.full((1100, 1100), 255, np.uint8)
    for marker_id, x, y in [
        *((marker.marker_id, *marker.world_corners_m[0]) for marker in marker_list),
        (10, 2.65, 4.35),
    ]:
        left, top = round(50 + x * 100), round(50 + (10 - y) * 100)
        image[top:top + 71, left:left + 71] = marker_image(marker_id, 71)
    observed_at = datetime.now(UTC)
    photo = workflow.upload(
        pid, PRINCIPAL, "PHOTO", "synthetic-board.png", cv2.imencode(".png", image)[1].tobytes(),
    )
    capture = CaptureCommand(
        expected_version=1, artifact_id=photo.artifact_id, observed_at=observed_at,
        calibration_markers=marker_list, obstacle_marker={
            "marker_id": 10, "entity_id": crate.entity_id, "length_m": 1.2, "width_m": 0.8,
        },
    )
    url = f"/api/v1/projects/{pid}/observations"
    response = client.post(url, json=capture.model_dump(mode="json"))
    assert response.status_code == 201, response.text
    proposal = response.json()
    assert proposal["footprint"] and proposal["review_status"] == "REVIEW_REQUIRED"
    queued = workflow.queue_capture(pid, PRINCIPAL, capture)
    assert workflow.queue_capture(pid, PRINCIPAL, capture).job_id == queued.job_id
    assert run_one(workflow)
    waiting = workflow.job(PRINCIPAL, queued.job_id, pid)
    assert waiting.status == "WAITING_FOR_REVIEW", waiting.error
    assert str(waiting.result_id) == proposal["observation_id"]
    second = workflow.queue_capture(pid, PRINCIPAL, capture.model_copy(update={
        "observed_at": observed_at + timedelta(seconds=1),
    }))
    assert run_one(workflow)
    later = workflow.job(PRINCIPAL, second.job_id, pid)
    assert later.status == "WAITING_FOR_REVIEW", later.error
    review(client, pid, waiting.result_id, "OBSERVATION", "APPROVED", 1)
    assert workflow.job(PRINCIPAL, queued.job_id, pid).status == "SUCCEEDED"
    assert client.get(f"{url}/{waiting.result_id}").json() == proposal | {"review_status": "APPROVED"}
    with workflow.project(pid, PRINCIPAL) as store:
        stored = store.record(pid, "observation", waiting.result_id)
        assert stored.payload == proposal
        assert store.snapshot(pid).observations[0].review_status == "APPROVED"
    assert run_one(workflow)
    review(client, pid, later.result_id, "OBSERVATION", "REJECTED", 2)
    assert workflow.job(PRINCIPAL, second.job_id, pid).status == "FAILED_FINAL"
    assert client.get(f"{url}/{later.result_id}").json()["review_status"] == "REJECTED"
    assert run_one(workflow)


def test_match_rejection_ends_job_and_corrected_artifact_supersedes_it(atlas):
    client, workflow, pid = atlas
    source = (ATLAS / "sources/supplier-eta-revised.eml").read_bytes()
    _, waiting = import_revised_email(workflow, pid, source.replace(b"ASSET-UPS-01", b"ASSET-UPS-99"), 1)
    assert waiting.status == "WAITING_FOR_REVIEW", waiting.error
    review(client, pid, waiting.result_id, "MATCH", "REJECTED", 1)
    url = f"/api/v1/projects/{pid}/matches/{waiting.result_id}"
    rejected = workflow.job(PRINCIPAL, waiting.job_id, pid)
    assert rejected.status == "FAILED_FINAL" and rejected.result_id == waiting.result_id
    assert client.get(url).json()["review_status"] == "REJECTED"
    corrected = workflow.upload(pid, PRINCIPAL, "EMAIL", "corrected.eml", source)
    request = {"expected_version": 2, "artifact_id": str(corrected.artifact_id)}
    response = client.post(f"{url}/corrections", json=request)
    assert response.status_code == 202, response.text
    assert run_one(workflow)  # Review-triggered analysis.
    assert run_one(workflow)  # Corrected import.
    replacement_id = response.json()["job_id"]
    final = client.get(url).json()
    assert final["corrected_artifact_id"] == str(corrected.artifact_id)
    assert final["replacement_job_id"] == replacement_id
    with workflow.project(pid, PRINCIPAL) as store:
        snapshot = store.snapshot(pid)
        event = snapshot.events[-1]
        assert event.kind == "MATCH_CORRECTED"
        assert any(ref.artifact_id == corrected.artifact_id and ref.evidence_id in event.evidence_ids
                   for ref in snapshot.evidence)
    assert client.post(f"{url}/corrections", json=request).json()["job_id"] == replacement_id
