import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from importlib import import_module
from pathlib import Path
from uuid import UUID

import cv2
import numpy as np
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from benchmarks.capture import OBSTACLE_ID, TAG_SIDE, marker_image, markers
from passage.api.main import create_app
from passage.application.jobs import run_one
from passage.persistence.platform import PlatformStore
from passage.settings import Settings

ROOT = Path(__file__).resolve().parents[3]


class InProcessAtlasClient:
    """Use the operations seed against ASGI, running the real worker before poll requests."""

    def __init__(self, client, workflow):
        self.client = client
        self.workflow = workflow

    def request(self, path, body=None, *, mime="application/json", expected=200):
        if path.startswith("/api/v1/jobs/") and body is None:
            run_one(self.workflow)
        result = self.client.request(
            "GET" if body is None else "POST", path, content=body, headers={"Content-Type": mime}
        )
        assert result.status_code == expected, result.text
        return result.content

    def json(self, path, payload=None, *, expected=200):
        body = json.dumps(payload).encode() if payload is not None else None
        return json.loads(self.request(path, body, expected=expected))


def moved_obstacle_png():
    photo = np.full((1100, 1100), 255, np.uint8)

    def paste(tag_id, x, y):
        left, top = round(50 + x * 100), round(50 + (10 - y) * 100)
        photo[top : top + 71, left : left + 71] = marker_image(tag_id, 71)

    for marker in markers():
        paste(marker.marker_id, *marker.world_corners_m[0])
    paste(OBSTACLE_ID, 7.5 - TAG_SIDE / 2, 6.1 + TAG_SIDE / 2)
    ok, encoded = cv2.imencode(".png", photo)
    assert ok
    return encoded.tobytes()


def obstacle(snapshot, crate_id):
    return next(
        element
        for element in snapshot["geometry"]["elements"]
        if element["entity_id"] == crate_id and element["planning_role"] == "OBSTACLE"
    )


@pytest.mark.postgres
def test_approved_atlas_capture_publishes_geometry_evidence_and_analysis(tmp_path, monkeypatch):
    url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    monkeypatch.setenv("PASSAGE_DATABASE_URL", url)
    command.upgrade(Config(str(ROOT / "backend" / "alembic.ini")), "head")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    seed = import_module("atlas_smoke").seed
    settings = Settings(
        database_url=url,
        artifact_root=tmp_path,
        allow_local_project_access=True,
        app_secret="",
        principal_tokens={},
        model_provider="disabled",
    )
    app = create_app(settings)

    with TestClient(app) as client:
        api = InProcessAtlasClient(client, app.state.workflow)
        project_id = seed(api)
        prefix = f"/api/v1/projects/{project_id}"
        source = api.json(f"{prefix}/snapshot")
        assert source["observations"] == []
        old_version = source["world_version"]
        at = source["effective_at"]
        crate_id = next(
            entity["entity_id"]
            for entity in source["entities"]
            if entity["canonical_tag"] == "CRATE-01"
        )
        original = obstacle(client.get(f"{prefix}/snapshot", params={"at": at}).json(), crate_id)

        photo = moved_obstacle_png()
        uploaded = client.post(
            f"{prefix}/artifacts",
            data={"kind": "PHOTO"},
            files={"file": ("board.png", photo, "image/png")},
        )
        assert uploaded.status_code == 201, uploaded.text
        photo_id = uploaded.json()["artifact_id"]
        observed_at = min(datetime.now(UTC) - timedelta(seconds=1), datetime.fromisoformat(at))
        proposal = api.json(
            f"{prefix}/observations",
            {
                "artifact_id": photo_id,
                "observed_at": observed_at.isoformat(),
                "expected_version": old_version,
            },
            expected=201,
        )
        assert proposal["review_status"] == "REVIEW_REQUIRED"
        assert proposal["entity_candidates"] == [crate_id]
        assert proposal["source_sha256"] == hashlib.sha256(photo).hexdigest()
        assert proposal["evidence"][0]["locator"]["type"] == "photo_region"
        assert api.json(f"{prefix}/snapshot")["observations"] == []
        assert (
            obstacle(client.get(f"{prefix}/snapshot", params={"at": at}).json(), crate_id)
            == original
        )

        review = {
            "target_id": proposal["observation_id"],
            "target_type": "OBSERVATION",
            "expected_version": old_version,
            "decision": "APPROVED",
            "reason": "Checked the synthetic obstacle capture.",
        }
        receipt = api.json(f"{prefix}/reviews", review, expected=201)
        assert receipt["world_version"] == old_version + 1
        assert api.json(f"{prefix}/reviews", review, expected=201) == receipt
        with app.state.workflow.sessions() as session:
            queued = PlatformStore(session).job_for_key(
                UUID(project_id), f"analysis:review:{receipt['event_id']}"
            )
        assert queued is not None
        assert queued.operation == "ANALYSIS" and queued.status == "QUEUED"
        assert queued.world_version == receipt["world_version"]
        finished = api.json(f"/api/v1/jobs/{queued.job_id}")
        assert finished["status"] == "SUCCEEDED", finished
        run_id = finished["result_id"]

    with TestClient(create_app(settings)) as restarted:
        projected = restarted.get(f"{prefix}/snapshot", params={"at": at})
        assert projected.status_code == 200, projected.text
        world = projected.json()
        moved = obstacle(world, crate_id)
        assert world["world_version"] == receipt["world_version"]
        assert world["observations"][0]["review_status"] == "APPROVED"
        assert moved["state"] == "OBSERVED"
        assert moved["footprint"] != original["footprint"]
        assert np.mean(moved["footprint"], axis=0) == pytest.approx([7.5, 6.1], abs=0.03)
        baseline = restarted.get(f"{prefix}/snapshot", params={"version": old_version, "at": at})
        assert baseline.status_code == 200
        assert obstacle(baseline.json(), crate_id) == original

        evidence_id = proposal["evidence"][0]["evidence_id"]
        assert evidence_id in moved["evidence_ids"]
        evidence = restarted.get(f"{prefix}/evidence/{evidence_id}").json()
        assert evidence["reference"]["locator"]["type"] == "photo_region"
        assert evidence["artifact"]["artifact_id"] == photo_id
        assert restarted.get(f"{prefix}/artifacts/{photo_id}").content == photo

        analysis = restarted.get(f"{prefix}/analyses/{run_id}")
        assert analysis.status_code == 200, analysis.text
        result = analysis.json()
        assert result["world_version"] == receipt["world_version"]
        assert any(item["evidence_id"] == evidence_id for item in result["evidence"])
        assert any(
            finding["category"] == "OBSERVATION" and crate_id in finding["affected_ids"]
            for finding in result["finding_records"]
        )

        metrics = restarted.get(f"{prefix}/metrics")
        assert metrics.status_code == 200, metrics.text
        assert metrics.json()["model_provider"] == "disabled"
        assert metrics.json()["provider_usage"] == []
        assert metrics.json()["actions"]["ANALYSIS_COMPLETED"]["count"] == 2
