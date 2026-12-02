"""Same-origin browser sign-in for the hosted workspace."""

from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from passage.application.access import SESSION_COOKIE, SESSION_LIFETIME, create_browser_session
from passage.application.errors import PassageError

router = APIRouter(prefix="/api/v1/session", include_in_schema=False)


@router.get("")
def login() -> HTMLResponse:
    return HTMLResponse(
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<title>Sign in to PASSAGE</title><main><h1>Sign in to PASSAGE</h1>'
        '<form method="post"><label>Project access token '
        '<input type="password" name="token" autocomplete="current-password" required>'
        '</label> <button>Sign in</button></form></main></html>',
        headers={"Cache-Control": "no-store", "Content-Security-Policy":
                 "default-src 'none'; form-action 'self'; frame-ancestors 'none'"},
    )


@router.post("")
async def sign_in(request: Request) -> RedirectResponse:
    settings = request.app.state.settings
    origin = settings.public_app_url.rstrip("/")
    if request.headers.get("origin") != origin or (
        urlsplit(origin).scheme != "https" and not settings.allow_local_project_access
    ):
        raise PassageError(403, "FORBIDDEN", "A same-origin HTTPS sign-in is required.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise PassageError(413, "VALIDATION_ERROR", "Sign-in request exceeds the limit.")
        body.extend(chunk)
    try:
        values = parse_qs(body.decode(), max_num_fields=1)
    except (ValueError, UnicodeError):
        raise PassageError(422, "VALIDATION_ERROR", "The sign-in request is invalid.") from None
    session = create_browser_session(settings, "Bearer " + values.get("token", [""])[0])
    response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
    response.set_cookie(
        SESSION_COOKIE, session, max_age=SESSION_LIFETIME, httponly=True,
        secure=urlsplit(origin).scheme == "https", samesite="strict",
    )
    return response
