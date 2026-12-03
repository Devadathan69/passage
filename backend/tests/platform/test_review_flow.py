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


def test_formal_certificates_are_versioned_project_scoped_and_replayable(atlas):
    import asyncio

    from mcp.shared.memory import create_connected_server_and_client_session

    from benchmarks.workspace import recovery_request
    from passage.intelligence.verification import checker
    from passage.mcp.server import create_server, mcp_principal

    client, workflow, pid = atlas
    prefix = f"/api/v1/projects/{pid}"
    first_checks = client.get(f"{prefix}/verifications").json()["items"]
    assert first_checks
    old_id = first_checks[0]["verification_id"]
    old_certificate = client.get(f"{prefix}/verifications/{old_id}/certificate").json()

    _, job = import_revised_email(workflow, pid, (ATLAS / "sources/supplier-eta-revised.eml").read_bytes(), 1)
    assert job.status == "SUCCEEDED", job.error
    result = client.get(f"{prefix}/analyses/{job.result_id}").json()
    records = client.get(f"{prefix}/verifications", params={"world_version": 2}).json()["items"]
    assert {item["verification_id"] for item in records} == set(result["verification_ids"])
    check = next(item for item in records if item["certificate_type"] == "access")
    key = check["verification_id"]
    compiled = checker._LOCAL.is_file() or checker._INSTALLED.is_file()
    assert check["status"] == ("FORMALLY_VERIFIED" if compiled else "VERIFIER_UNAVAILABLE")
    assert check["world_version"] == 2 and check["analysis_id"] == str(job.result_id)
    assert check["human_approval_required"] and check["subject_id"] in result["proof_ids"]
    certificate = client.get(f"{prefix}/verifications/{key}/certificate").json()
    assert certificate["input_digest"] == check["input_digest"]
    assert certificate["certificate_digest"] == check["certificate_digest"]
    assert certificate["assumptions"] and certificate["evidence_ids"]
    stale = client.get(f"{prefix}/verifications/{old_id}").json()
    assert stale["status"] == "STALE" and stale["recorded_status"] == first_checks[0]["status"]
    assert client.get(f"{prefix}/verifications/{old_id}/certificate").json() == old_certificate
    assert client.post(f"{prefix}/verifications/{key}/replay?world_version=1").status_code == 409
    other = client.post("/api/v1/projects", json={"name": "Second synthetic project"}).json()["project_id"]
    assert client.get(f"/api/v1/projects/{other}/verifications/{key}").status_code == 404
    with workflow.project(pid, PRINCIPAL) as store:
        snapshot = store.snapshot(pid)
    _, _, config = atlas_model()
    plan = recovery_request(snapshot, config)
    proposal = client.post(f"{prefix}/scenarios", json={
        "parent_version": 2, "changes": [change.model_dump(mode="json") for change in plan.scenarios[0].changes],
    })
    assert proposal.status_code == 201, proposal.text
    scenario_id = proposal.json()["scenario_id"]
    queued = client.post(f"{prefix}/scenarios/{scenario_id}/evaluate", json={
        "expected_version": 2, "permitted_windows": [w.model_dump(mode="json") for w in plan.permitted_windows],
    })
    assert queued.status_code == 202, queued.text
    assert run_one(workflow)
    branch = client.get(f"/api/v1/jobs/{queued.json()['job_id']}").json()
    assert branch["status"] == "SUCCEEDED", branch["error"]
    recovery = client.get(f"{prefix}/scenario-results/{branch['result_id']}").json()
    recovery_key, = recovery["verification_ids"]
    recovery_check = client.get(f"{prefix}/verifications/{recovery_key}").json()
    assert recovery_check["scenario_id"] == scenario_id
    assert recovery_check["analysis_id"] == branch["result_id"]
    assert recovery_check["certificate_type"] == "recovery" and recovery_check["status"] == check["status"]
    assert recovery["candidates"][0]["status"] == "MODEL_VERIFIED"
    server = create_server(client.app.state.projects, client.app.state.settings)

    async def check_mcp():
        token = mcp_principal.set(PRINCIPAL)
        try:
            async with create_connected_server_and_client_session(server) as session:
                request = {"request": {"project_id": str(pid), "world_version": 2, "verification_id": key}}
                for name, expected in [
                    ("get_verification_result", check), ("get_formal_certificate", certificate),
                    ("verify_dependency", check),
                ]:
                    call = await session.call_tool(name, request)
                    assert not call.isError and call.structuredContent["result"] == expected
                branch_call = await session.call_tool("verify_recovery_plan", {"request": {
                    **request["request"], "verification_id": recovery_key,
                }})
                assert not branch_call.isError and branch_call.structuredContent["result"] == recovery_check
                investigation = await session.call_tool("get_investigation_results", {"request": {
                    "kind": "recovery", "project_id": str(pid), "world_version": 2, "reference_id": branch["result_id"],
                }})
                assert investigation.structuredContent["result"]["verifications"] == [recovery_check]
                wrong = await session.call_tool("verify_recovery_plan", request)
                assert wrong.structuredContent["result"]["code"] == "VALIDATION_ERROR"
        finally:
            mcp_principal.reset(token)

    asyncio.run(check_mcp())
    assert client.get(f"{prefix}/snapshot").json()["world_version"] == 2


def test_replaying_after_verifier_recovery_preserves_both_attempts(atlas, monkeypatch, tmp_path):
    from passage.intelligence.verification import checker

    if not (checker._INSTALLED.is_file() or checker._LOCAL.is_file()):
        pytest.skip("Build the pinned Lean executable to exercise a verifier recovery.")
    client, workflow, pid = atlas
    prefix = f"/api/v1/projects/{pid}"
    with monkeypatch.context() as env:
        env.setattr(checker, "_LOCAL", tmp_path / "missing-local-checker")
        env.setattr(checker, "_INSTALLED", tmp_path / "missing-installed-checker")
        _, job = import_revised_email(workflow, pid, (ATLAS / "sources/supplier-eta-revised.eml").read_bytes(), 1)
        assert job.status == "SUCCEEDED", job.error
        before = client.get(f"{prefix}/analyses/{job.result_id}").json()
        original = next(row for row in client.get(f"{prefix}/verifications").json()["items"]
                        if row["certificate_type"] == "access")
        assert original["status"] == "VERIFIER_UNAVAILABLE"

    key = original["verification_id"]
    retry = client.post(f"{prefix}/verifications/{key}/replay?world_version=2")
    assert retry.status_code == 200, retry.text
    accepted = retry.json()
    assert accepted["status"] == "FORMALLY_VERIFIED"
    assert accepted["input_digest"] == original["input_digest"]
    assert accepted["certificate_digest"] == original["certificate_digest"]
    assert client.get(f"{prefix}/verifications/{key}").json() == original
    new_key = accepted["verification_id"]
    after = client.get(f"{prefix}/analyses/{job.result_id}").json()
    assert after["verification_ids"] == [*before["verification_ids"], new_key]
    assert client.post(f"{prefix}/verifications/{key}/replay?world_version=2").json() == accepted
    assert client.get(f"{prefix}/analyses/{job.result_id}").json() == after


def test_retries_link_checks_only_to_the_recorded_computation(atlas):
    from benchmarks.workspace import recovery_request
    from passage.application.jobs import run_bundle
    from passage.application.queries import save_bundle
    from passage.application.verification import check_requests, save_recovery
    from passage.intelligence.recovery import evaluate_recovery
    from passage.intelligence.verification import analysis_requests, recovery_requests

    _, workflow, pid = atlas
    with workflow.project(pid, PRINCIPAL) as store:
        snapshot = store.snapshot(pid)
    bundle = run_bundle(workflow, snapshot).model_copy(update={"run_id": uuid4()})
    requests = analysis_requests(snapshot, bundle)
    checks = check_requests(requests, pid, snapshot.world_version, bundle.run_id)
    legacy = bundle.model_copy(deep=True)
    legacy.metrics.duration_ms = 1234
    for proof in legacy.discovery.proofs:
        proof.run.duration_ms = 4321
    with workflow.project(pid, PRINCIPAL, write=True) as store:
        store.save_analysis(legacy)
        different = bundle.model_copy(update={"impact": None, "status": "INCONCLUSIVE"})
        assert not save_bundle(store, different, checks).verification_ids
        assert all(store.maybe_record(pid, "formal_result", r.verification_id) is None for _, r in checks)
        linked = save_bundle(store, bundle, checks)
        assert linked.metrics.duration_ms == 1234
        assert linked.verification_ids == [r.verification_id for _, r in checks]
        assert save_bundle(store, bundle, checks) == linked

    _, _, config = atlas_model()
    inputs = recovery_request(snapshot, config)
    computed = evaluate_recovery(inputs)
    assert computed.candidates[0].status == "MODEL_VERIFIED"
    incomplete = computed.model_copy(deep=True)
    first = incomplete.candidates[0]
    first.status, first.rank, first.impact, first.motion = "UNRESOLVED", None, None, None
    first.unresolved_requirements = ["Candidate evaluation budget exhausted."]
    for mcp_inputs in (None, {"case": "same candidate set"}):
        key = uuid4()
        requests = recovery_requests(inputs, computed, key)
        checks = check_requests(requests, pid, snapshot.world_version, key)
        with workflow.project(pid, PRINCIPAL, write=True) as store:
            save_recovery(store, key, incomplete, [], inputs=mcp_inputs)
            retried = save_recovery(store, key, computed, checks, inputs=mcp_inputs)
            assert retried == incomplete and not retried.verification_ids
            assert all(store.maybe_record(pid, "formal_result", r.verification_id) is None for _, r in checks)


def test_recovery_respects_reviewed_spatial_dependency_on_each_branch(atlas):
    import asyncio

    from mcp.shared.memory import create_connected_server_and_client_session

    from benchmarks.workspace import recovery_request
    from passage.contracts.common import TimeInterval
    from passage.mcp.server import create_server, mcp_principal

    client, workflow, pid = atlas
    prefix = f"/api/v1/projects/{pid}"
    _, arrival_job = import_revised_email(
        workflow, pid, (ATLAS / "sources/supplier-eta-revised.eml").read_bytes(), 1,
    )
    assert arrival_job.status == "SUCCEEDED"
    with workflow.project(pid, PRINCIPAL) as store:
        proof, = store.analysis(pid, arrival_job.result_id).discovery.proofs
    review(client, pid, proof.proof_id, "DEPENDENCY", "REJECTED", 2)
    assert run_one(workflow)
    with workflow.project(pid, PRINCIPAL) as store:
        snapshot = store.snapshot(pid, 3)

    _, _, config = atlas_model()
    inputs = recovery_request(snapshot, config)
    # Moving the ETA leaves the reviewed geometry intact. Moving the wall changes its basis.
    closure = snapshot.planned_site_changes[0]
    late = closure.effective_at + timedelta(days=1)
    inputs.scenarios[0].changes[0].parameters = {"expected_at": late.isoformat()}
    inputs.permitted_windows[0].window = TimeInterval(start=late, end=late + timedelta(days=1))
    ids = []
    for scenario in inputs.scenarios:
        saved = client.post(f"{prefix}/scenarios", json={
            "parent_version": 3, "changes": [c.model_dump(mode="json") for c in scenario.changes],
        })
        assert saved.status_code == 201, saved.text
        ids.append(saved.json()["scenario_id"])
    options = {
        "permitted_windows": [w.model_dump(mode="json") for w in inputs.permitted_windows],
        "candidate_ids": ids[1:],
    }
    queued = client.post(f"{prefix}/scenarios/{ids[0]}/evaluate", json={"expected_version": 3, **options})
    assert queued.status_code == 202, queued.text
    assert run_one(workflow)
    job = client.get("/api/v1/jobs/" + queued.json()["job_id"]).json()
    assert job["status"] == "SUCCEEDED", job["error"]
    worker = client.get(f"{prefix}/scenario-results/{job['result_id']}").json()

    async def via_mcp():
        server = create_server(client.app.state.projects, client.app.state.settings)
        token = mcp_principal.set(PRINCIPAL)
        try:
            async with create_connected_server_and_client_session(server) as session:
                call = await session.call_tool("optimize_recovery", {"request": {
                    "project_id": str(pid), "scenario_id": ids[0], "constraints": options,
                    "allowed_actions": inputs.allowed_actions, "objective": inputs.objective,
                }})
                assert not call.isError
                return call.structuredContent["result"]
        finally:
            mcp_principal.reset(token)

    pair = (str(snapshot.movements[0].activity_id), str(closure.activity_id))
    for output in (worker, asyncio.run(via_mcp())):
        blocked, rescheduled = output["candidates"]
        assert blocked["impact"]["status"] == "FEASIBLE_IN_MODEL"
        assert blocked["motion"]["status"] == "BLOCKED_IN_MODEL"
        assert rescheduled["status"] == "MODEL_VERIFIED"
        results = [client.get(f"{prefix}/verifications/{key}").json() for key in output["verification_ids"]]
        assert [r["scenario_id"] for r in results] == ids
        assert results[0]["status"] == "INCONCLUSIVE"
        assert all(r["certificate_type"] == "recovery" for r in results)
        edge_sets = []
        for record in results:
            cert = client.get(f"{prefix}/verifications/{record['verification_id']}/certificate").json()
            edge_sets.append({(e["source"], e["target"]) for e in cert["instance"]["edges"]})
        assert pair not in edge_sets[0]
        assert pair in edge_sets[1]
