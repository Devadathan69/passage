"""Exercise the live Atlas import and persisted results through REST."""

import argparse
import asyncio
import hashlib
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID, uuid5

from smoke import ApiClient, require

ATLAS = Path(__file__).resolve().parents[1] / "data" / "atlas"
REVISED_EMAIL = ATLAS / "sources" / "supplier-eta-revised.eml"


def upload(api: ApiClient, prefix: str, kind: str, name: str, mime: str, content: bytes) -> dict:
    query = urlencode({"kind": kind, "filename": name})
    artifact = json.loads(
        api.request(f"{prefix}/artifacts?{query}", content, mime=mime, expected=201)
    )
    require(
        artifact["sha256"] == hashlib.sha256(content).hexdigest(),
        "The artifact registration returned the wrong checksum.",
    )
    return artifact


def wait_for_job(api: ApiClient, job_id: str, timeout: float = 120) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = api.json(f"/api/v1/jobs/{job_id}")
        if job["status"] == "SUCCEEDED":
            return job
        if job["status"] in {"WAITING_FOR_REVIEW", "FAILED_FINAL"}:
            code = (job.get("error") or {}).get("code")
            raise RuntimeError(f"Job {job_id} ended in {job['status']} ({code}).")
        time.sleep(0.4)
    raise RuntimeError(f"Timed out waiting for job {job_id}.")


def baseline_inputs() -> tuple[dict, dict]:
    snapshot = json.loads((ATLAS / "starter.json").read_text(encoding="utf-8"))["snapshot"]
    config_bytes = (ATLAS / "ifc" / "model-inputs.json").read_bytes()
    config = json.loads(config_bytes)
    source_id = snapshot["project_id"]
    namespace = UUID(source_id)
    scope = {"project_id": source_id, "world_version": 0}
    for tag in ("FLOOR-01", "WALL-PLANT", "CRATE-01"):
        snapshot["entities"].append(
            {
                **scope,
                "entity_id": str(uuid5(namespace, tag)),
                "canonical_tag": tag,
                "display_name": tag,
                "lifecycle_status": "ACTIVE",
                "type": "OBSTACLE" if tag == "CRATE-01" else "ELEMENT",
            }
        )
    config_id = str(uuid5(namespace, "model-inputs.json"))
    evidence_id = str(uuid5(namespace, f"{config_id}:movement"))
    snapshot["artifacts"].append(
        {
            **scope,
            "artifact_id": config_id,
            "kind": "DOCUMENT",
            "file_name": "model-inputs.json",
            "sha256": hashlib.sha256(config_bytes).hexdigest(),
            "size_bytes": len(config_bytes),
            "mime_type": "application/json",
            "source": "Team-authored synthetic Project Atlas fixture",
            "revision": 1,
            "uploaded_at": snapshot["project"]["created_at"],
            "synthetic": True,
        }
    )
    snapshot["version"]["artifact_revisions"][config_id] = 1
    snapshot["evidence"].append(
        {
            **scope,
            "evidence_id": evidence_id,
            "artifact_id": config_id,
            "source_kind": "movement_definition",
            "locator": {
                "type": "text_span",
                "start": 0,
                "end": len(config_bytes.decode("utf-8")),
            },
            "source_version": 1,
        }
    )
    move = config["movement"]
    ids = {e["canonical_tag"]: e["entity_id"] for e in snapshot["entities"]}
    snapshot["movements"] = [
        {
            "activity_id": ids[move["activity"]],
            "equipment_id": ids[move["equipment"]],
            "floor_id": ids[move["floor"]],
            "start": move["start"],
            "target": move["target"],
            "vertical_limit_m": move["vertical_limit_m"],
            "evidence_ids": [evidence_id],
        }
    ]
    return snapshot, config


def capture_profile(entity_id: str) -> dict:
    # The reference corners and obstacle dimensions are from the printed Atlas board.
    corners = [(0.15, 9.85), (9.15, 9.85), (9.15, 0.85), (0.15, 0.85)]
    side = 0.70
    return {
        "calibration_markers": [
            {
                "marker_id": index,
                "world_corners_m": [(x, y), (x + side, y), (x + side, y - side), (x, y - side)],
            }
            for index, (x, y) in enumerate(corners)
        ],
        "obstacle_marker": {
            "entity_id": entity_id,
            "marker_id": 10,
            "length_m": 1.2,
            "width_m": 0.8,
        },
    }


def seed(api: ApiClient) -> str:
    snapshot, config = baseline_inputs()
    project = api.json(
        "/api/v1/projects",
        {"name": "Project Atlas", "timezone": "Asia/Kolkata", "synthetic": True},
        expected=201,
    )
    project_id = project["project_id"]
    prefix = f"/api/v1/projects/{project_id}"
    artifact_bindings = {}
    for source in snapshot["artifacts"]:
        name = source["file_name"]
        directory = "ifc" if name == "model-inputs.json" else "sources"
        result = upload(
            api,
            prefix,
            source["kind"],
            name,
            source["mime_type"],
            (ATLAS / directory / name).read_bytes(),
        )
        artifact_bindings[source["artifact_id"]] = result["artifact_id"]

    baseline = upload(
        api,
        prefix,
        "DOCUMENT",
        "atlas-baseline.json",
        "application/json",
        json.dumps(snapshot).encode("utf-8"),
    )
    ifc = upload(
        api,
        prefix,
        "IFC",
        "atlas.ifc",
        "application/x-step",
        (ATLAS / "ifc" / "atlas.ifc").read_bytes(),
    )
    tags = {e["canonical_tag"]: e["entity_id"] for e in snapshot["entities"]}
    job = api.json(
        f"{prefix}/imports",
        {
            "artifact_ids": [ifc["artifact_id"]],
            "expected_world_version": project["world_version"],
            "idempotency_key": "atlas-baseline",
            "options": {
                "baseline_artifact_id": baseline["artifact_id"],
                "artifact_bindings": artifact_bindings,
                "storey_global_id": config["storey_global_id"],
                "declared_complete_storey": config["declared_complete_storey"],
                "capture_profile": capture_profile(str(uuid5(UUID(project_id), tags["CRATE-01"]))),
                "entity_bindings": {
                    gid: str(uuid5(UUID(project_id), tags[tag]))
                    for tag, gid in config["global_ids"].items()
                },
            },
        },
        expected=202,
    )
    finished = wait_for_job(api, job["job_id"])
    first_run = api.json(f"{prefix}/analyses/{finished['result_id']}")
    require(bool(first_run["proof_ids"]), "The baseline has no computed dependency proof.")
    require(
        first_run["impact"]["status"] == "FEASIBLE_IN_MODEL",
        "The live Atlas baseline has unexpected schedule feasibility.",
    )
    saved = api.json(f"{prefix}/snapshot")
    require(bool(saved["geometry"]["model_artifact_id"]), "The imported IFC has no GLB artifact.")
    print(f"Seeded Atlas in {project_id} at version {saved['world_version']}.", file=sys.stderr)
    return project_id


async def enqueue_via_mcp(url: str, project_id: UUID, artifact_id: str, request: dict) -> dict:
    from mcp_smoke import connect, tool_payload

    async with connect(url) as session:
        await session.initialize()
        response = await session.call_tool("build_twin", {
            "request": {"project_id": str(project_id), "artifact_ids": [artifact_id]},
            "expected_world_version": request["expected_world_version"],
            "idempotency_key": request["idempotency_key"],
        })
        require(not response.isError, "MCP could not queue the Atlas import.")
        job = tool_payload(response)
        require(job["project_id"] == str(project_id), "MCP job belongs to another project.")
        return job


def submit(
    api: ApiClient, project_id: UUID, email: Path, *, expect_queued: bool, mcp: str | None = None,
) -> str:
    prefix = f"/api/v1/projects/{project_id}"
    project = api.json(prefix)
    artifact = upload(api, prefix, "EMAIL", email.name, "message/rfc822", email.read_bytes())
    request = {
        "artifact_ids": [artifact["artifact_id"]],
        "expected_world_version": project["world_version"],
        "idempotency_key": f"eta-{artifact['sha256']}",
        "options": {},
    }
    endpoint = f"{prefix}/imports"
    job = (
        asyncio.run(asyncio.wait_for(enqueue_via_mcp(mcp, project_id, artifact["artifact_id"], request), 45))
        if mcp else api.json(endpoint, request, expected=202)
    )
    duplicate = api.json(endpoint, request, expected=202)
    require(job["job_id"] == duplicate["job_id"], "Duplicate submission enqueued a second job.")
    if expect_queued:
        require(
            duplicate["status"] == "QUEUED", "The job was claimed while the worker was stopped."
        )
    return job["job_id"]


def verify(
    api: ApiClient,
    project_id: UUID,
    job_id: UUID,
    email: Path,
    expected_impact: str,
    web: str = "http://127.0.0.1:3000",
) -> None:
    prefix = f"/api/v1/projects/{project_id}"
    job = wait_for_job(api, str(job_id))
    analysis = api.json(f"{prefix}/analyses/{job['result_id']}")
    version = analysis["world_version"]
    snapshot = api.json(f"{prefix}/snapshot?version={version}")
    prior = api.json(f"{prefix}/snapshot?version={version - 1}")
    event = snapshot["events"][-1]
    require(
        snapshot["world_version"] == version
        and prior["world_version"] + 1 == version
        and len(snapshot["events"]) == len(prior["events"]) + 1
        and event["world_version"] == version,
        "The revised email did not create exactly one new versioned event.",
    )
    require(
        analysis["impact"]["status"] == expected_impact and bool(analysis["limitations"]),
        "The recorded analysis did not return the expected modeled impact and limits.",
    )
    require(bool(analysis["proof_ids"]), "The analysis returned no dependency proof.")
    proof = api.json(f"{prefix}/proofs/{analysis['proof_ids'][0]}")
    require(
        proof["world_version"] == version and bool(proof["evidence"]),
        "The saved proof has no evidence for its world version.",
    )
    content = email.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    source = next((a for a in snapshot["artifacts"] if a["sha256"] == digest), None)
    require(source is not None, "The new snapshot does not link the revised email.")
    require(
        api.request(f"{prefix}/artifacts/{source['artifact_id']}") == content,
        "The stored revision no longer matches its source bytes.",
    )
    source_refs = [
        e["evidence_id"] for e in snapshot["evidence"] if e["artifact_id"] == source["artifact_id"]
    ]
    require(bool(source_refs), "The revised email has no source evidence locator.")
    check = api.json(f"{prefix}/evidence/{source_refs[0]}")
    require(
        check["reference"]["artifact_id"] == source["artifact_id"],
        "The stored source locator references a different artifact.",
    )
    metrics = analysis["metrics"]
    duration = metrics.get("duration_ms")
    require(
        isinstance(duration, (int, float)) and duration >= 0, "The run has no measured duration."
    )
    telemetry = api.json(f"{prefix}/metrics")
    require(
        telemetry["actions"].get("IMPORT_SUCCEEDED", {}).get("count", 0) >= 2,
        "The project metrics are missing completed import audit events.",
    )
    provider = telemetry["model_provider"]
    model = metrics.get("model_id") or ("disabled" if provider == "disabled" else "no recorded call")
    print(
        f"Verified Atlas version {version}, proof {proof['proof_id']}, "
        f"impact {expected_impact}, analysis {duration:.1f} ms, model {model}."
    )
    pinned = urlencode({"project": str(project_id), "version": version, "run": job["result_id"]})
    print(f"{web.rstrip('/')}/twin?{pinned}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed", help="Create a fresh synthetic project with a real IFC import.")
    amend = commands.add_parser("submit", help="Upload an email and queue analysis.")
    amend.add_argument("project_id", type=UUID)
    amend.add_argument("--email", type=Path, default=REVISED_EMAIL)
    amend.add_argument("--expect-queued", action="store_true")
    amend.add_argument("--mcp", help="Queue through the independent MCP client.")
    check = commands.add_parser(
        "verify", help="Check persisted job, input, prior version and proof."
    )
    check.add_argument("project_id", type=UUID)
    check.add_argument("job_id", type=UUID)
    check.add_argument("--web", help="Browser origin for the pinned result URL.")
    check.add_argument("--email", type=Path, default=REVISED_EMAIL)
    check.add_argument("--expected-impact", default="INFEASIBLE_IN_MODEL")
    args = parser.parse_args()
    api = ApiClient(args.api)
    if args.command == "seed":
        print(seed(api))
    elif args.command == "submit":
        print(submit(api, args.project_id, args.email, expect_queued=args.expect_queued, mcp=args.mcp))
    else:
        web = args.web or (args.api if args.api.startswith("https://") else "http://127.0.0.1:3000")
        verify(api, args.project_id, args.job_id, args.email, args.expected_impact, web)


if __name__ == "__main__":
    main()
