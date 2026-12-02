import os
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from passage.api.main import create_app
from passage.application.projects import ProjectService
from passage.contracts.world import ProjectCreate
from passage.persistence.database import make_engine
from passage.settings import Settings


def test_browser_session_requires_matching_origin(tmp_path):
    token = uuid4().hex
    origin = "https://passage.test"
    settings = Settings(
        artifact_root=tmp_path, app_secret="", principal_tokens={"tester": token},
        public_app_url=origin, allow_local_project_access=False,
    )
    with TestClient(create_app(settings), base_url=origin) as client:
        attempts = {"token": token}
        path = "/api/v1/session"
        assert client.post(path, data=attempts).status_code == 403
        login = client.post(path, data=attempts, headers={"Origin": origin}, follow_redirects=False)
        assert login.status_code == 303
        assert "HttpOnly" in login.headers["set-cookie"]
        assert "Secure" in login.headers["set-cookie"]
        assert "SameSite=strict" in login.headers["set-cookie"]
        reply = client.post("/api/v1/projects", json={})
        assert reply.status_code == 403
        assert client.post("/api/v1/projects", json={}, headers={"Origin": origin}).status_code == 422


@pytest.mark.postgres
def test_project_membership_scopes_metadata_and_changes(tmp_path):
    url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    owner, visitor = uuid4().hex, uuid4().hex
    owner_name, visitor_name = f"owner-{uuid4().hex}", f"visitor-{uuid4().hex}"
    settings = Settings(
        database_url=url, artifact_root=tmp_path, app_secret="",
        principal_tokens={owner_name: owner, visitor_name: visitor}, allow_local_project_access=False,
    )
    owner_auth, visitor_auth = {"Authorization": f"Bearer {owner}"}, {"Authorization": f"Bearer {visitor}"}
    with TestClient(create_app(settings)) as client:
        root = "/api/v1/projects"
        created = client.post(root, json={"name": "Membership test"}, headers=owner_auth)
        assert created.status_code == 201
        project_id = created.json()["project_id"]
        path = f"{root}/{project_id}"
        assert client.get(path, headers=visitor_auth).status_code == 404
        assert client.get(root, headers=visitor_auth).json()["projects"] == []
        members = f"{path}/members"
        assert client.post(members, json={"principal": visitor_name, "role": "viewer"},
                           headers=owner_auth).status_code == 204
        assert client.get(path, headers=visitor_auth).status_code == 200
        assert client.post(members, json={"principal": visitor_name, "role": "owner"},
                           headers=visitor_auth).status_code == 403
        assert client.post(members, json={"principal": owner_name, "role": "viewer"},
                           headers=owner_auth).status_code == 409


def test_settings_errors_do_not_echo_input_tokens():
    token = uuid4().hex
    with pytest.raises(ValidationError) as invalid:
        Settings(principal_tokens={"bad principal": token})
    assert token not in str(invalid.value)
    assert token[:20] not in str(invalid.value)


@pytest.mark.postgres
def test_legacy_authenticated_projects_remain_visible_after_upgrade(monkeypatch, tmp_path):
    url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    schema = "legacy_test_" + uuid4().hex
    engine = make_engine(Settings(database_url=url))
    scoped_url = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"}).render_as_string(
        hide_password=False
    )
    token = uuid4().hex
    config = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        monkeypatch.setenv("PASSAGE_DATABASE_URL", scoped_url)
        monkeypatch.setenv("PASSAGE_APP_SECRET", token)
        monkeypatch.setenv("PASSAGE_LEGACY_PROJECT_OWNER", "")
        monkeypatch.setenv("PASSAGE_PRINCIPAL_TOKENS", "{}")
        command.upgrade(config, "0001_projects")
        settings = Settings(database_url=scoped_url, app_secret=token, artifact_root=tmp_path)
        legacy_engine = make_engine(settings)
        try:
            service = ProjectService(sessionmaker(legacy_engine))
            orphan = service.create_project(ProjectCreate(name="Phase 0 migration test"))
        finally:
            legacy_engine.dispose()
        command.upgrade(config, "head")
        headers = {"Authorization": f"Bearer {token}"}
        with TestClient(create_app(settings)) as client:
            listed = client.get("/api/v1/projects", headers=headers)
            assert listed.status_code == 200
            assert [entry["project_id"] for entry in listed.json()["projects"]] == [str(orphan.project_id)]
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        engine.dispose()
