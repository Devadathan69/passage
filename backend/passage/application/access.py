"""Shared local access policy. User identities and project membership follow in M1."""

import hmac

from passage.settings import Settings

from .errors import PassageError


def require_project_access(settings: Settings, authorization: str | None) -> None:
    expected = settings.app_secret.get_secret_value()
    if expected:
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.lower() == "bearer" and hmac.compare_digest(
            token.encode("utf-8"), expected.encode("utf-8")
        ):
            return
        raise PassageError(401, "UNAUTHORIZED", "A valid bearer token is required.")
    if not settings.allow_local_project_access:
        raise PassageError(403, "FORBIDDEN", "Project access is disabled in this environment.")
