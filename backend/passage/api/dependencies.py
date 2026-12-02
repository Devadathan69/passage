"""Request-scoped authentication and application services."""

from typing import Annotated

from fastapi import Depends, Header, Request

from passage.application.access import SESSION_COOKIE, read_browser_session, require_project_access
from passage.application.errors import PassageError
from passage.application.projects import ProjectService


def projects(request: Request) -> ProjectService:
    return request.app.state.projects


def project_access(request: Request, authorization: Annotated[str | None, Header()] = None) -> str | None:
    settings = request.app.state.settings
    if authorization is None and (cookie := request.cookies.get(SESSION_COOKIE)):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if request.headers.get("origin") != settings.public_app_url.rstrip("/"):
                raise PassageError(403, "FORBIDDEN", "A same-origin browser request is required.")
        return read_browser_session(settings, cookie)
    return require_project_access(settings, authorization)


Projects = Annotated[ProjectService, Depends(projects)]
Principal = Annotated[str | None, Depends(project_access)]
