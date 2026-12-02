"""Phase 0 project routes and the reserved Section 11.1 operation map."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from pydantic import Field

from passage.contracts.common import ErrorResponse, NonEmpty, Versioned
from passage.contracts.world import Project, ProjectCreate, ProjectList

from .dependencies import Principal, Projects, project_access

router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(project_access)],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    },
)


@router.post("/projects", status_code=201, tags=["projects"], responses={503: {"model": ErrorResponse}})
def create_project(request: ProjectCreate, response: Response, projects: Projects, principal: Principal) -> Project:
    project = projects.create_project(request, principal)
    response.headers["Location"] = f"/api/v1/projects/{project.project_id}"
    return project


@router.get("/projects", tags=["projects"], responses={503: {"model": ErrorResponse}})
def list_projects(
    projects: Projects, principal: Principal, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)
) -> ProjectList:
    return projects.list_projects(limit=limit, offset=offset, principal=principal)


@router.get(
    "/projects/{project_id}",
    tags=["projects"],
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def get_project(project_id: UUID, projects: Projects, principal: Principal) -> Project:
    return projects.get_project(project_id, principal)


class Membership(Versioned):
    principal: NonEmpty = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    role: Literal["owner", "editor", "viewer"]


@router.post(
    "/projects/{project_id}/members", status_code=204, tags=["projects"],
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def grant_access(
    project_id: UUID, membership: Membership, projects: Projects, principal: Principal,
) -> Response:
    projects.grant_access(project_id, principal, membership.principal, membership.role)
    return Response(status_code=204)
