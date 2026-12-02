import asyncio
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import httpx
from starlette.responses import JSONResponse

from passage.api.limits import RequestRateLimit

ARCHIVE_COMMAND = Path(__file__).resolve().parents[3] / "infra" / "artifact_archive.py"


def test_http_budget_limits_requests_and_exempts_health():
    monitored = RequestRateLimit(JSONResponse({"status": "ok"}), requests_per_minute=2)

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=monitored), base_url="https://passage.test"
        ) as client:
            assert (await client.get("/api/v1/session")).status_code == 200
            assert (await client.post("/mcp")).status_code == 200
            limited = await client.get("/api/v1/projects")
            assert limited.status_code == 429
            assert int(limited.headers["retry-after"]) > 0
            assert (await client.get("/readyz")).status_code == 200

    asyncio.run(check())


def test_archive_requires_every_registered_object(tmp_path):
    source, restored = tmp_path / "source", tmp_path / "restored"
    source.mkdir()
    restored.mkdir()
    content = b"Synthetic supplier evidence."
    digest = hashlib.sha256(content).hexdigest()
    relative = Path(digest[:2]) / digest
    manifest = json.dumps([{"digest": digest, "size": len(content)}]).encode()

    def action(operation, root, raw):
        return subprocess.run(
            [sys.executable, str(ARCHIVE_COMMAND), operation, str(root)],
            input=raw, capture_output=True, timeout=10,
        )

    assert action("backup", source, manifest).returncode != 0
    (source / relative).parent.mkdir()
    (source / relative).write_bytes(content)
    archive = action("backup", source, manifest)
    assert archive.returncode == 0
    assert action("restore", restored, archive.stdout).returncode == 0
    assert action("verify", restored, manifest).returncode == 0
    assert (restored / relative).read_bytes() == content
