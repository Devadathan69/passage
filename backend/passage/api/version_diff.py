"""Authorized comparison of two explicit world versions."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from passage.application.version_diff import MAX_RESULTS, VersionDiff, compare_versions
from passage.application.workflow import Workflow
from passage.contracts.common import ErrorResponse, WorldVersion

from .dependencies import Principal
from .live import get_workflow

router = APIRouter(
    prefix="/api/v1",
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422, 503)},
)


@router.get("/projects/{project_id}/version-diff", tags=["world"])
def get_version_diff(
    project_id: UUID,
    principal: Principal,
    workflow: Annotated[Workflow, Depends(get_workflow)],
    from_version: Annotated[WorldVersion, Query()],
    to_version: Annotated[WorldVersion, Query()],
    limit: Annotated[int, Query(ge=1, le=MAX_RESULTS)] = MAX_RESULTS,
) -> VersionDiff:
    with workflow.project(project_id, principal) as store:
        before = store.snapshot(project_id, from_version)
        after = store.snapshot(project_id, to_version)
    return compare_versions(before, after, limit=limit)
