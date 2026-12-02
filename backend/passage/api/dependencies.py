"""Request-scoped authentication and application services."""

from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer

from passage.application.access import SESSION_COOKIE, read_browser_session, require_project_access
from passage.application.errors import PassageError
from passage.application.projects import ProjectService


def projects(request: Request) -> ProjectService:
    return request.app.state.projects


bearer = HTTPBearer(scheme_name="ProjectBearer", auto_error=False)
browser = APIKeyCookie(name=SESSION_COOKIE, scheme_name="ProjectBrowserSession", auto_error=False)


def project_access(
    request: Request,
    bearer_credential: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
    cookie: Annotated[str | None, Security(browser)],
) -> str | None:
    authorization = request.headers.get("authorization")
    settings = request.app.state.settings
    if authorization is None and cookie:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if request.headers.get("origin") != settings.public_app_url.rstrip("/"):
                raise PassageError(403, "FORBIDDEN", "A same-origin browser request is required.")
        return read_browser_session(settings, cookie)
    return require_project_access(settings, authorization)


Projects = Annotated[ProjectService, Depends(projects)]
Principal = Annotated[str | None, Depends(project_access)]
