import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from passage.api.main import create_app
from passage.contracts.world import Project
from passage.settings import Settings

pytestmark = pytest.mark.postgres


def test_creation_survives_restart_and_matches_migration(tmp_path, monkeypatch):
    test_url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not test_url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")

    monkeypatch.setenv("PASSAGE_DATABASE_URL", test_url)
    alembic_file = Path(__file__).resolve().parents[2] / "alembic.ini"
    config = Config(str(alembic_file))
    command.upgrade(config, "head")
    command.check(config)

    settings = Settings(
        allow_local_project_access=True, app_secret="", artifact_root=tmp_path
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/readyz").status_code == 200
        response = client.post("/api/v1/projects", json={"name": "Atlas integration fixture"})
        assert response.status_code == 201
        location = response.headers["location"]
        project = Project.model_validate(response.json())
        assert project.world_version == 0
        assert project.synthetic

    with TestClient(create_app(settings)) as restarted:
        assert restarted.get(location).json() == project.model_dump(mode="json")
        assert restarted.get("/api/v1/projects?limit=1").json()["projects"][0]["project_id"] == str(
            project.project_id
        )
