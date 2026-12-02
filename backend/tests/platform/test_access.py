import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from passage.api.main import create_app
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
