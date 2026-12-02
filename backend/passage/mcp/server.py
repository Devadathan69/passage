"""Transport-neutral tools and an authenticated local HTTP transport."""

from contextvars import ContextVar
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy.exc import DBAPIError, TimeoutError
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from passage.application.access import require_project_access, unauthorized
from passage.application.errors import PassageError, unavailable
from passage.application.projects import ProjectService
from passage.application.workflow import Workflow
from passage.contracts.mcp import ProjectLookupResult
from passage.settings import Settings

from .groups import register_tools

mcp_principal: ContextVar[str | None] = ContextVar("mcp_principal")


def authorized_principal() -> str | None:
    try:
        return mcp_principal.get()
    except LookupError:
        raise unauthorized() from None


def create_server(projects: ProjectService, settings: Settings) -> FastMCP:
    server = FastMCP(
        "PASSAGE",
        instructions="Read versioned PASSAGE records, evaluate modeled conditions and retrieve supporting evidence.",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=settings.mcp_allowed_hosts,
            allowed_origins=settings.allowed_origins,
        ),
    )

    workflow = Workflow(projects.sessions, settings)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
    def get_project(project_id: UUID) -> ProjectLookupResult:
        """Read persisted project metadata by its canonical project UUID."""
        try:
            principal = authorized_principal()
            project = projects.get_project(project_id, principal)
            with workflow.project(project_id, principal) as store:
                store.audit(project_id, "MCP_GET_PROJECT", principal=principal,
                            world_version=project.world_version)
        except PassageError as error:
            return ProjectLookupResult(
                project_id=project_id, status="ERROR", error=error.response
            )
        except (DBAPIError, TimeoutError):
            return ProjectLookupResult(
                project_id=project_id, status="ERROR", error=unavailable().response
            )
        return ProjectLookupResult(
            project_id=project_id,
            world_version=project.world_version,
            status="FOUND",
            project=project,
        )

    register_tools(server, workflow, authorized_principal)
    return server


def authenticated_http(app: ASGIApp, settings: Settings) -> ASGIApp:
    async def wrapped(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            try:
                principal = require_project_access(settings, Headers(scope=scope).get("authorization"))
            except PassageError as error:
                response = JSONResponse(
                    error.response.model_dump(mode="json"),
                    status_code=error.status_code,
                    headers={"WWW-Authenticate": "Bearer"} if error.status_code == 401 else None,
                )
                await response(scope, receive, send)
                return
            token = mcp_principal.set(principal)
            try:
                await app(scope, receive, send)
            finally:
                mcp_principal.reset(token)
        else:
            await app(scope, receive, send)

    return wrapped
