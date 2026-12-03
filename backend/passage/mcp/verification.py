"""Project-scoped access to version-pinned verification attempts."""

from collections.abc import Callable
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from passage.application.verification import (
    RecordedVerification,
    certificate_for,
    replay,
    result_for,
)
from passage.application.workflow import Principal, Workflow
from passage.contracts.common import ErrorResponse, ProjectScoped
from passage.intelligence.verification import VerificationRequest


class VerificationLookup(ProjectScoped):
    verification_id: UUID


def register_verification(server: FastMCP, workflow: Workflow, principal: Callable[[], Principal], call) -> None:
    from passage.application.workflow import check_version

    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    compute = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False)

    @server.tool(annotations=read)
    async def get_verification_result(request: VerificationLookup) -> RecordedVerification | ErrorResponse:
        """Read the status, exact theorem and assumptions of one recorded mathematical claim."""
        def run():
            with workflow.project(request.project_id, principal()) as store:
                result = result_for(store, request.project_id, request.verification_id)
                check_version(request.project_id, result.world_version, request.world_version)
                return result
        return await call(request.project_id, "GET_VERIFICATION_RESULT", run)

    @server.tool(annotations=read)
    async def get_formal_certificate(request: VerificationLookup) -> VerificationRequest | ErrorResponse:
        """Download the normalized inputs and witness for an authorized verification."""
        def run():
            with workflow.project(request.project_id, principal()) as store:
                result = certificate_for(store, request.project_id, request.verification_id)
                check_version(request.project_id, result.world_version, request.world_version)
                return result
        return await call(request.project_id, "GET_FORMAL_CERTIFICATE", run)

    def register(name, kind, description):
        @server.tool(name=name, description=description, annotations=compute)
        async def verify(request: VerificationLookup) -> RecordedVerification | ErrorResponse:
            return await call(request.project_id, name.upper(), lambda: replay(
                workflow, principal(), request.project_id, request.verification_id, request.world_version, kind,
            ))

    register("verify_schedule", "schedule", "Recheck a recorded schedule assignment against its encoded constraints.")
    register("verify_infeasibility", "infeasibility", "Recheck a recorded mathematical contradiction witness.")
    register("verify_dependency", "dependency", "Recheck a recorded dependency path or access-window implication.")
    register("verify_recovery_plan", "recovery", "Recheck a recorded hypothetical recovery schedule and permissions.")
