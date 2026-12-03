"""Call the real PASSAGE server through the official MCP client session."""

import argparse
import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from smoke import ApiClient, access_token, require

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def connect(url: str | None) -> AsyncIterator[ClientSession]:
    if url:
        token = access_token()
        headers = {"Authorization": f"Bearer {token}"} if token else None
        async with (
            httpx.AsyncClient(headers=headers, timeout=15) as http,
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            yield session
    else:
        env = {
            name: value
            for name, value in os.environ.items()
            if name.startswith("PASSAGE_") or name == "PYTHONPATH"
        }
        if token := access_token():
            env.setdefault("PASSAGE_MCP_STDIO_TOKEN", token)
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "passage.mcp"],
            cwd=ROOT / "backend",
            env=env,
        )
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            yield session


def tool_payload(result: CallToolResult) -> dict:
    envelope = result.structuredContent or {}
    value = envelope.get("result", envelope)
    require(isinstance(value, dict), "Unexpected MCP structured payload.")
    return value


async def check_formal(session, rest, prefix, analysis):
    checks = [rest.json(f"{prefix}/verifications/{key}") for key in analysis["verification_ids"]]
    accepted = [item for item in checks if item["status"] == "FORMALLY_VERIFIED"
                and item["certificate_type"] in {"access", "infeasibility"}]
    require(accepted, "The Atlas run has no accepted movement-window or schedule contradiction certificate.")
    for result in accepted:
        key = result["verification_id"]
        args = {"request": {"project_id": analysis["project_id"], "world_version": analysis["world_version"],
                            "verification_id": key}}
        lookup = await session.call_tool("get_verification_result", args)
        require(not lookup.isError and tool_payload(lookup) == result, "Formal result differs across transports.")
        cert = await session.call_tool("get_formal_certificate", args)
        require(not cert.isError and tool_payload(cert) == rest.json(f"{prefix}/verifications/{key}/certificate"),
                "Formal certificate differs across transports.")
        tool = "verify_dependency" if result["certificate_type"] == "access" else "verify_infeasibility"
        replay = await session.call_tool(tool, args)
        require(not replay.isError and tool_payload(replay) == result, "Replay differs from the stored check.")


async def check(args: argparse.Namespace) -> None:
    project_id = str(args.project_id)
    async with connect(args.url) as session:
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        require(
            {"get_project", "build_twin", "get_job_status", "get_evidence", "discover_dependencies"}
            <= tools,
            "The MCP server did not advertise the required tools.",
        )

        found = await session.call_tool("get_project", {"project_id": project_id})
        project = tool_payload(found)
        if args.denied:
            error = project.get("error") or project
            require(
                error.get("code") in {"FORBIDDEN", "NOT_FOUND", "PROJECT_NOT_FOUND"}
                and project.get("project") is None,
                "The MCP server did not return a scoped access error.",
            )
            denied = await session.call_tool("get_formal_certificate", {
                "request": {"project_id": project_id, "world_version": 1, "verification_id": project_id},
            })
            require(tool_payload(denied).get("code") in {"FORBIDDEN", "NOT_FOUND"},
                    "Certificate access was not scoped to the authorized project.")
            return
        require(
            not found.isError
            and project.get("status") == "FOUND"
            and project.get("project_id") == project_id,
            "MCP get_project did not return the requested project.",
        )
        require(
            project["project"]["world_version"] == project["world_version"],
            "MCP project version does not match the envelope.",
        )
        malformed = await session.call_tool(
            "get_job_status", {"request": {"project_id": "invalid-fixture-project", "job_id": project_id}}
        )
        require(
            malformed.isError and tool_payload(malformed).get("code") == "VALIDATION_ERROR"
            and "invalid-fixture-project" not in str(malformed.model_dump()),
            "MCP did not return a redacted structured validation error.",
        )
        if args.job_id:
            job_id = str(args.job_id)
            for delay in (0.2, 0.4, 0.8, 1.6, 3, 5, 5, 5):
                result = await session.call_tool(
                    "get_job_status", {"request": {"project_id": project_id, "job_id": job_id}}
                )
                job = tool_payload(result)
                if result.isError or job.get("status") not in {"QUEUED", "RUNNING", "FAILED_RETRYABLE"}:
                    break
                await asyncio.sleep(delay)
            rest = ApiClient(args.api)
            require(
                not result.isError and job == rest.json(f"/api/v1/jobs/{job_id}"),
                "MCP and REST returned different durable job records.",
            )
            require(job["status"] == "SUCCEEDED", "The recorded job is incomplete.")
            prefix = f"/api/v1/projects/{project_id}"
            analysis = rest.json(f"{prefix}/analyses/{job['result_id']}")
            require(bool(analysis["proof_ids"]), "The run has no dependency proof.")
            proof_id = analysis["proof_ids"][0]
            proof = await session.call_tool(
                "get_evidence",
                {"request": {"project_id": project_id, "reference_id": proof_id, "kind": "proof"}},
            )
            evidence = tool_payload(proof)
            require(
                not proof.isError
                and evidence.get("proof") == rest.json(f"{prefix}/proofs/{proof_id}"),
                "MCP and REST returned different proof evidence.",
            )
            if args.require_formal:
                await check_formal(session, rest, prefix, analysis)
            version = analysis["world_version"]
            snapshot = rest.json(f"{prefix}/snapshot?version={version}")
            discovered = await session.call_tool(
                "discover_dependencies",
                {
                    "request": {
                        "project_id": project_id,
                        "world_version": version,
                        "effective_at": snapshot["effective_at"],
                    }
                },
            )
            candidate = tool_payload(discovered)
            require(
                not discovered.isError
                and candidate.get("world_version") == version
                and proof_id in {item["proof_id"] for item in candidate.get("proofs", [])},
                "MCP discovery did not reproduce the saved dependency proof.",
            )
            print(f"MCP matched REST job {job_id} and proof {proof_id}.")
        print(f"MCP smoke passed for {project_id} at world version {project['world_version']}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("--url", help="Streamable HTTP URL. Omit for stdio.")
    parser.add_argument(
        "--api", default="http://127.0.0.1:8000", help="REST base URL for comparison."
    )
    parser.add_argument(
        "--job-id", type=UUID, help="Compare a completed analysis job and its proof."
    )
    parser.add_argument("--denied", action="store_true", help="Expect project access to be denied.")
    parser.add_argument("--require-formal", action="store_true", help="Replay a recorded Atlas mathematical claim.")
    args = parser.parse_args()
    if args.require_formal and not args.job_id:
        parser.error("--require-formal requires --job-id")
    asyncio.run(asyncio.wait_for(check(args), 60))


if __name__ == "__main__":
    main()
