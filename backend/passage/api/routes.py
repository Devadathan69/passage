"""Phase 0 project routes and the reserved Section 11.1 operation map."""

from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.exceptions import RequestValidationError

from passage.application.errors import not_implemented
from passage.contracts.common import ErrorResponse
from passage.contracts.world import Project, ProjectCreate, ProjectList

from .dependencies import Projects, project_access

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
def create_project(request: ProjectCreate, response: Response, projects: Projects) -> Project:
    project = projects.create_project(request)
    response.headers["Location"] = f"/api/v1/projects/{project.project_id}"
    return project


@router.get("/projects", tags=["projects"], responses={503: {"model": ErrorResponse}})
def list_projects(
    projects: Projects, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)
) -> ProjectList:
    return projects.list_projects(limit=limit, offset=offset)


@router.get(
    "/projects/{project_id}",
    tags=["projects"],
    responses={404: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def get_project(project_id: UUID, projects: Projects) -> Project:
    return projects.get_project(project_id)


# Route declarations make the planned names and verbs discoverable in OpenAPI.
# Bodies and query parameters are bound with their actual service implementations.
PLANNED_ROUTES = (
    ("POST", "/projects/{project_id}/artifacts", "upload_artifact"),
    ("GET", "/projects/{project_id}/artifacts/{artifact_id}", "get_artifact"),
    ("POST", "/projects/{project_id}/imports", "start_import"),
    ("GET", "/jobs/{job_id}", "get_job_status"),
    ("GET", "/projects/{project_id}/snapshot", "get_snapshot"),
    ("GET", "/projects/{project_id}/geometry", "get_geometry"),
    ("GET", "/projects/{project_id}/entities/{entity_id}", "get_entity"),
    ("GET", "/projects/{project_id}/graph", "get_graph"),
    ("GET", "/projects/{project_id}/events", "list_events"),
    ("POST", "/projects/{project_id}/observations", "submit_observation"),
    ("POST", "/projects/{project_id}/reviews", "submit_review"),
    ("POST", "/projects/{project_id}/events", "create_event"),
    ("POST", "/projects/{project_id}/analyses", "start_analysis"),
    ("GET", "/projects/{project_id}/analyses/{run_id}", "get_analysis"),
    ("GET", "/projects/{project_id}/findings", "list_findings"),
    ("GET", "/projects/{project_id}/proofs/{proof_id}", "get_proof"),
    ("POST", "/projects/{project_id}/scenarios", "create_scenario"),
    ("POST", "/projects/{project_id}/scenarios/{scenario_id}/evaluate", "evaluate_scenario"),
    ("GET", "/projects/{project_id}/scenarios/{scenario_id}", "get_scenario"),
    ("GET", "/projects/{project_id}/metrics", "get_metrics"),
)


def planned(operation: str) -> Callable[[Request], None]:
    def endpoint(request: Request) -> None:
        ids, errors = {}, []
        for name, value in request.path_params.items():
            try:
                ids[name] = UUID(value)
            except ValueError:
                errors.append({"loc": ("path", name), "type": "uuid_parsing"})
        if errors:
            raise RequestValidationError(errors)
        raise not_implemented(operation, ids.get("project_id"))

    return endpoint

for method, path, operation in PLANNED_ROUTES:
    parameters = [
        {
            "name": segment.strip("{}"),
            "in": "path",
            "required": True,
            "schema": {"type": "string", "format": "uuid"},
        }
        for segment in path.split("/")
        if segment.startswith("{")
    ]
    router.add_api_route(
        path,
        planned(operation),
        methods=[method],
        operation_id=operation,
        status_code=501,
        response_model=ErrorResponse,
        openapi_extra={"parameters": parameters} if parameters else None,
        tags=["planned after Phase 0"],
    )
