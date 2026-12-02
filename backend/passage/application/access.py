"""Identify REST and MCP callers using the same environment-backed credentials."""

import hashlib
import hmac
import time

from passage.settings import Settings

from .errors import PassageError

SESSION_COOKIE = "passage_session"
SESSION_LIFETIME = 3600


def _tokens(settings: Settings) -> dict[str, str]:
    tokens = {
        principal: token.get_secret_value()
        for principal, token in settings.principal_tokens.items()
    }
    if secret := settings.app_secret.get_secret_value():
        tokens.setdefault("legacy", secret)
    return tokens


def _same(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode(), right.encode())


def require_project_access(settings: Settings, authorization: str | None) -> str | None:
    tokens = _tokens(settings)
    if authorization is not None:
        scheme, _, token = authorization.partition(" ")
        matches = [
            principal for principal, secret in tokens.items()
            if secret and _same(secret, token)
        ]
        if scheme.lower() == "bearer" and len(matches) == 1:
            return matches[0]
    if not tokens and authorization is None:
        if settings.allow_local_project_access:
            return None
        raise PassageError(403, "FORBIDDEN", "Project access is disabled in this environment.")
    raise unauthorized()


def unauthorized() -> PassageError:
    return PassageError(401, "UNAUTHORIZED", "Valid project credentials are required.")


def _session_signature(token: str, payload: str) -> str:
    return hmac.new(token.encode(), ("passage-session:" + payload).encode(), hashlib.sha256).hexdigest()


def create_browser_session(settings: Settings, authorization: str) -> str:
    principal = require_project_access(settings, authorization)
    if principal is None:
        raise unauthorized()
    payload = f"{principal}:{int(time.time()) + SESSION_LIFETIME}"
    return f"{payload}:{_session_signature(_tokens(settings)[principal], payload)}"


def read_browser_session(settings: Settings, cookie: str) -> str:
    fields = cookie.split(":")
    if len(fields) != 3:
        raise unauthorized()
    principal, expires, signature = fields
    token = _tokens(settings).get(principal)
    if (
        not token or not expires.isascii() or not expires.isdecimal() or len(expires) > 12
        or int(expires) <= time.time()
        or not _same(_session_signature(token, f"{principal}:{expires}"), signature)
    ):
        raise unauthorized()
    return principal
