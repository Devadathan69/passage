import os
from base64 import b64decode
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from passage.api.main import create_app
from passage.application.jobs import run_one
from passage.persistence.database import make_engine
from passage.settings import Settings

BACKEND = Path(__file__).resolve().parents[2]
ATLAS = BACKEND.parent / "data/atlas"
WALL_GLOBAL_ID = "0iyjEdT$9MFAHaIqyQpKoM"
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aDVsAAAAASUVORK5CYII="
)


@pytest.fixture
def isolated_database(monkeypatch):
    url = os.environ.get("PASSAGE_TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set PASSAGE_TEST_DATABASE_URL to a disposable PostgreSQL database.")
    schema = f"dataset_test_{uuid4().hex}"
    engine = make_engine(Settings(database_url=url))
    scoped = make_url(url).update_query_dict({"options": f"-csearch_path={schema}"})
    try:
        with engine.begin() as connection:
            connection.execute(CreateSchema(schema))
        scoped_url = scoped.render_as_string(hide_password=False)
        monkeypatch.setenv("PASSAGE_DATABASE_URL", scoped_url)
        command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")
        yield scoped_url
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True, if_exists=True))
        engine.dispose()


@pytest.mark.postgres
def test_dataset_job_exposes_source_provenance_and_scoped_previews(isolated_database, tmp_path):
    owner, outsider = uuid4().hex, uuid4().hex
    app = create_app(Settings(
        database_url=isolated_database, artifact_root=tmp_path, app_secret="",
        principal_tokens={"owner": owner, "outsider": outsider}, allow_local_project_access=False,
    ))
    owner_auth = {"Authorization": f"Bearer {owner}"}
    outsider_auth = {"Authorization": f"Bearer {outsider}"}
    note = f"IFC GlobalId {WALL_GLOBAL_ID}\n<script>untrusted evidence</script>\n".encode()
    sources = {
        "models/atlas.ifc": (ATLAS / "ifc/atlas.ifc").read_bytes(),
        "sources/plant.txt": note,
        "sources/print-board.html": (ATLAS / "captures/print-board.html").read_bytes(),
        "sources/photo.png": PNG,
    }

    with TestClient(app, headers=owner_auth) as client:
        project = client.post("/api/v1/projects", json={"name": "Dataset integration"})
        assert project.status_code == 201, project.text
        project_url = project.headers["Location"]
        uploaded = {}
        for path, content in sources.items():
            response = client.post(
                f"{project_url}/artifacts", params={"filename": Path(path).name, "kind": "SOURCE"},
                content=content,
            )
            assert response.status_code == 201, response.text
            uploaded[path] = (response.json()["artifact_id"], response.headers["Location"])

        collection = f"{project_url}/datasets"
        request = {
            "name": "Atlas sources", "idempotency_key": "atlas-dataset-test",
            "sources": [{"path": path, "artifact_id": item[0]} for path, item in uploaded.items()],
        }
        queued = client.post(collection, json=request)
        assert queued.status_code == 202, queued.text
        location, job_id = queued.headers["Location"], queued.json()["job_id"]
        assert client.post(collection, json=request).json()["job_id"] == job_id
        assert client.post(collection, json={**request, "name": "Changed"}).status_code == 409
        assert run_one(app.state.workflow)
        finished = client.post(collection, json=request)
        assert (finished.json()["job_id"], finished.json()["status"]) == (job_id, "SUCCEEDED")
        assert not run_one(app.state.workflow)

        receipt = client.get(location)
        assert receipt.status_code == 200, receipt.text
        catalog = {item["path"]: item for item in receipt.json()["sources"]}
        assert {path: item["status"] for path, item in catalog.items()} == {
            "models/atlas.ifc": "parsed", "sources/plant.txt": "parsed",
            "sources/print-board.html": "archived", "sources/photo.png": "parsed",
        }

        model = catalog["models/atlas.ifc"]
        model_url = f"{location}/sources/{model['source_id']}"
        graph = client.get(f"{model_url}/graph", params={"node": WALL_GLOBAL_ID}).json()
        assert any(edge["kind"] == "HAS_OPENING" and edge["source"] == WALL_GLOBAL_ID
                   and edge["global_id"] for edge in graph["edges"])
        assert graph["cross_links"][0]["locator"] == {"line": 1}
        detail = client.get(model_url).json()
        assert detail["artifact_id"] == uploaded["models/atlas.ifc"][0]
        assert detail["sha256"] == sha256(sources["models/atlas.ifc"]).hexdigest()
        glb = client.get(f"{project_url}/artifacts/{model['model_artifact_id']}")
        assert glb.status_code == 200 and glb.content.startswith(b"glTF")

        note_url = f"{location}/sources/{catalog['sources/plant.txt']['source_id']}"
        note_preview = client.get(note_url)
        assert note_preview.headers["content-type"] == "application/json"
        assert note_preview.json()["preview"]["items"][1]["text"] == "<script>untrusted evidence</script>"
        assert client.get(f"{note_url}/preview").status_code == 404
        html_url = f"{location}/sources/{catalog['sources/print-board.html']['source_id']}"
        assert client.get(f"{html_url}/preview").status_code == 404
        original = client.get(uploaded["sources/print-board.html"][1])
        assert original.headers["content-type"] == "application/octet-stream"
        assert original.headers["content-disposition"].startswith("attachment;")
        photo_url = f"{location}/sources/{catalog['sources/photo.png']['source_id']}/preview"
        photo = client.get(photo_url)
        assert photo.status_code == 200 and photo.content == PNG
        assert photo.headers["content-type"] == "image/png"
        assert photo.headers["content-security-policy"] == "sandbox; default-src 'none'"

        for path in (location, f"{model_url}/graph", photo_url, uploaded["models/atlas.ifc"][1]):
            assert client.get(path, headers=outsider_auth).status_code == 404
