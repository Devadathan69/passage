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

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def connect(url: str | None) -> AsyncIterator[ClientSession]:
    if url:
        token = os.environ.get("PASSAGE_APP_SECRET")
        headers = {"Authorization": f"Bearer {token}"} if token else None
        async with (
            httpx.AsyncClient(headers=headers, timeout=10) as http,
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            yield session
    else:
        server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "passage.mcp"],
            cwd=ROOT / "backend",
            env={
                name: value for name, value in os.environ.items()
                if name.startswith("PASSAGE_") or name == "PYTHONPATH"
            },
        )
        async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
            yield session


async def check(project_id: UUID, url: str | None) -> None:
    async with connect(url) as session:
        await session.initialize()
        tools = {tool.name for tool in (await session.list_tools()).tools}
        assert {"get_project", "build_twin", "analyze_impact", "get_job_status"} <= tools
        found = await session.call_tool("get_project", {"project_id": str(project_id)})
        assert found.structuredContent is not None and not found.isError, found.model_dump()
        project = found.structuredContent
        assert project["status"] == "FOUND" and project["project_id"] == str(project_id), project
        assert project["project"]["world_version"] == project["world_version"]
        planned = await session.call_tool(
            "query_twin_at_time",
            {"request": {
                "project_id": str(project_id),
                "world_version": project["world_version"],
                "effective_at": project["project"]["created_at"],
            }},
        )
        assert planned.structuredContent is not None
        assert planned.structuredContent["code"] == "NOT_IMPLEMENTED"
        print(f"MCP smoke passed for {project['project']['name']} at world version {project['world_version']}.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", type=UUID)
    parser.add_argument("--url", help="Streamable HTTP URL. Omit for stdio.")
    args = parser.parse_args()
    asyncio.run(asyncio.wait_for(check(args.project_id, args.url), 45))


if __name__ == "__main__":
    main()
