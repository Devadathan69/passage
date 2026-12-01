"""Translate framework and application errors into the v1 error envelope."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError, TimeoutError
from starlette.exceptions import HTTPException

from passage.application.errors import PassageError, unavailable
from passage.contracts.common import ErrorCode, ErrorResponse, ValidationIssue

logger = logging.getLogger("passage.api")


def error_response(request: Request, error: ErrorResponse, status_code: int) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = error.model_copy(update={"request_id": request_id})
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers={"WWW-Authenticate": "Bearer"} if status_code == 401 else None,
    )


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(PassageError)
    async def application_error(request: Request, exc: PassageError) -> JSONResponse:
        return error_response(request, exc.response, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            ValidationIssue(path=list(issue["loc"]), code=issue["type"])
            for issue in exc.errors()
        ]
        return error_response(
            request,
            ErrorResponse(
                code="VALIDATION_ERROR", message="The request is invalid.", details=details
            ),
            422,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        code: ErrorCode = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        response = error_response(
            request, ErrorResponse(code=code, message=str(exc.detail)), exc.status_code
        )
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(TimeoutError)
    @app.exception_handler(DBAPIError)
    async def database_error(request: Request, exc: DBAPIError | TimeoutError) -> JSONResponse:
        logger.warning("database_request_failed", extra={"fields": {"type": type(exc).__name__}})
        return error_response(request, unavailable().response, 503)

    # Unexpected errors are handled by the access middleware so the ASGI server
    # does not print raw exceptions containing private inputs.
