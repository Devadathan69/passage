"""Run an Amber-compatible demonstration investigation through PASSAGE MCP."""

import argparse
import asyncio
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from pydantic import SecretStr

BACKEND = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND))

from passage.agent.investigate import (  # noqa: E402 - load the source checkout.
    MAX_RECOVERY_IDS,
    MAX_TOOL_CALLS,
    InvestigationReport,
    investigate,
)
from passage.agent.model import GeminiModel  # noqa: E402

SERVER_ENV = {
    "PASSAGE_DATABASE_URL", "PASSAGE_PRINCIPAL_TOKENS", "PASSAGE_MCP_STDIO_TOKEN",
    "PASSAGE_ALLOW_LOCAL_PROJECT_ACCESS", "PASSAGE_LEGACY_PROJECT_OWNER", "PASSAGE_APP_SECRET",
    "PASSAGE_ARTIFACT_ROOT", "PASSAGE_LOG_LEVEL",
}


@asynccontextmanager
async def connect(url: str | None) -> AsyncIterator[ClientSession]:
    token = os.environ.get("PASSAGE_ACCESS_TOKEN") or os.environ.get("PASSAGE_APP_SECRET")
    if url:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        async with (
            httpx.AsyncClient(headers=headers, timeout=20, trust_env=False) as http,
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            yield session
        return
    env = {key: os.environ[key] for key in SERVER_ENV if key in os.environ}
    if os.environ.get("PASSAGE_ACCESS_TOKEN"):
        env["PASSAGE_MCP_STDIO_TOKEN"] = token
    process = StdioServerParameters(
        command=sys.executable, args=["-m", "passage.mcp"], cwd=BACKEND, env=env,
    )
    # MCP errors and results are surfaced as redacted report codes.
    with open(os.devnull, "w") as stderr:  # noqa: ASYNC230
        async with stdio_client(process, errlog=stderr) as (read, write), ClientSession(read, write) as session:
            yield session


async def run(args: argparse.Namespace) -> InvestigationReport:
    async with httpx.AsyncClient(timeout=25, trust_env=False) as client:
        model = GeminiModel(
            client, SecretStr(os.environ.get("PASSAGE_GEMINI_API_KEY", "")),
            os.environ.get("PASSAGE_GEMINI_MODEL", ""),
        )
        try:
            async with asyncio.timeout(args.timeout + 5), connect(args.url) as session:
                async with asyncio.timeout(5):
                    await session.initialize()
                report = await investigate(
                    session, model, project_id=args.project_id, world_version=args.world_version,
                    question=args.question, job_id=args.job_id, run_id=args.run_id,
                    recovery_ids=tuple(args.recovery_id), tool_limit=args.tool_limit,
                    timeout=args.timeout,
                )
            return report
        except TimeoutError:
            reason = "INVESTIGATION_TIMEOUT"
        except Exception:  # noqa: BLE001 - transport errors may contain headers or payloads.
            reason = "MCP_CONNECTION_FAILED"
        return InvestigationReport(
            project_id=args.project_id, world_version=args.world_version, model_id=model.model_id,
            reason=reason,
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("world_version", type=int)
    parser.add_argument("question")
    parser.add_argument("--url", help="Streamable HTTP URL. Omit to start the local stdio server.")
    parser.add_argument("--job-id", type=UUID, help="Poll an explicitly supplied registered job.")
    parser.add_argument("--run-id", type=UUID, help="Read the explicitly selected recorded analysis.")
    parser.add_argument(
        "--recovery-id", type=UUID, default=[], action="append",
        help="Read an explicitly selected recorded recovery result. Can be repeated.",
    )
    parser.add_argument("--timeout", type=float, default=90, help="Wall-time budget in seconds.")
    parser.add_argument("--tool-limit", type=int, default=MAX_TOOL_CALLS)
    args = parser.parse_args()
    if args.world_version < 0 or not 5 <= args.timeout <= 120 or not 2 <= args.tool_limit <= MAX_TOOL_CALLS:
        parser.error("Use a nonnegative version, a 5–120 second timeout and a supported tool limit.")
    if len(args.recovery_id) > MAX_RECOVERY_IDS:
        parser.error(f"Supply at most {MAX_RECOVERY_IDS} recovery result IDs.")
    if args.url:
        try:
            url = urlsplit(args.url)
            local_http = url.scheme == "http" and url.hostname in {"127.0.0.1", "::1", "localhost"}
            if not url.hostname or url.username is not None or url.query or url.fragment or (
                url.scheme != "https" and not local_http
            ):
                raise ValueError
        except ValueError:
            parser.error("Use HTTPS for remote MCP or HTTP on loopback, without embedded credentials.")
    if os.environ.get("PASSAGE_MODEL_PROVIDER") != "gemini":
        parser.error("Set PASSAGE_MODEL_PROVIDER=gemini for a live investigation.")
    try:
        report = asyncio.run(run(args))
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    print(report.model_dump_json(indent=2))
    sys.exit(0 if report.status == "COMPLETE" else 1)


if __name__ == "__main__":
    main()
