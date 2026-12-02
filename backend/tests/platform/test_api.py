from uuid import uuid4

from fastapi.testclient import TestClient

from passage.api.main import create_app
from passage.contracts.common import ErrorResponse
from passage.settings import Settings


def test_liveness_and_readiness_during_database_outage(tmp_path):
    settings = Settings(
        database_url="postgresql+psycopg://test:test@127.0.0.1:1/passage",
        artifact_root=tmp_path,
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/healthz").json() == {"schema_version": "1.0", "status": "ok"}
        response = client.get("/readyz")
        assert response.status_code == 503
        assert ErrorResponse.model_validate(response.json()).code == "UNAVAILABLE"


def test_project_policy_and_validation_redact_inputs():
    settings = Settings(app_secret="test-local-auth-value", allow_local_project_access=True)
    with TestClient(create_app(settings)) as client:
        denied = client.get("/api/v1/projects")
        assert denied.status_code == 401
        assert denied.headers["www-authenticate"] == "Bearer"

        headers = {"Authorization": "Bearer test-local-auth-value"}
        invalid = client.post(
            "/api/v1/projects", json={"timezone": "private-input"}, headers=headers
        )
        assert invalid.status_code == 422
        error = ErrorResponse.model_validate(invalid.json())
        assert error.code == "VALIDATION_ERROR"
        assert error.request_id == invalid.headers["x-request-id"]
        assert "private-input" not in invalid.text

    disabled_app = create_app(Settings(app_secret="", allow_local_project_access=False))
    with TestClient(disabled_app) as disabled:
        assert disabled.get("/api/v1/projects").status_code == 403


def test_live_routes_advertise_typed_input_and_validate_before_database():
    settings = Settings(app_secret="", allow_local_project_access=True)
    with TestClient(create_app(settings)) as client:
        paths = client.get("/openapi.json").json()["paths"]
        prefix = "/api/v1/projects/{project_id}"
        assert "202" in paths[prefix + "/imports"]["post"]["responses"]
        assert "application/json" in paths[prefix + "/imports"]["post"]["requestBody"]["content"]
        assert "multipart/form-data" in paths[prefix + "/artifacts"]["post"]["requestBody"]["content"]
        assert "200" in paths["/api/v1/jobs/{job_id}"]["get"]["responses"]
        assert client.post(f"/api/v1/projects/{uuid4()}/imports", json={}).status_code == 422
        assert client.get("/api/v1/projects/invalid/geometry").status_code == 422


def test_local_cors_matches_the_configured_origin():
    origin = "http://localhost:3000"
    client = TestClient(create_app(Settings(allowed_origins=[origin])))
    for value, expected in ((origin, 200), ("http://another.example", 400)):
        response = client.options(
            "/api/v1/projects",
            headers={"Origin": value, "Access-Control-Request-Method": "POST"},
        )
        assert response.status_code == expected
        if expected == 200:
            assert response.headers["access-control-allow-origin"] == origin
