"""Request-scoped dependency injection for transport adapters."""

from typing import Annotated

from fastapi import Depends, Header, Request

from passage.application.access import require_project_access
from passage.application.projects import ProjectService


def projects(request: Request) -> ProjectService:
    return request.app.state.projects


def project_access(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    require_project_access(request.app.state.settings, authorization)


Projects = Annotated[ProjectService, Depends(projects)]
