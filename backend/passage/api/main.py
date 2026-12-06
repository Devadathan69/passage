"""ASGI entry point for the local and containerized API."""

import logging
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from passage.application.errors import unavailable
from passage.application.projects import ProjectService
from passage.application.workflow import Workflow
from passage.contracts.common import ErrorResponse, HealthResponse
from passage.logging import configure_logging
from passage.persistence.database import make_engine
from passage.persistence.models import ProjectRow
from passage.settings import Settings

from .datasets import router as datasets_router
from .errors import error_response, install_handlers
from .limits import RequestRateLimit
from .live import router as live_router
from .routes import router
from .session import router as session_router
from .verification import router as verification_router
from .version_diff import router as version_diff_router

logger = logging.getLogger("passage.api")


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configure_logging(config.log_level)
        engine = make_engine(config)
        app.state.engine = engine
        sessions = sessionmaker(engine, expire_on_commit=False)
        app.state.projects = ProjectService(sessions)
        app.state.workflow = Workflow(sessions, config)
        app.state.storage = app.state.workflow.storage
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(title="PASSAGE", version="1.0", lifespan=lifespan)
    app.state.settings = config
    install_handlers(app)
    app.include_router(router)
    app.include_router(live_router)
    app.include_router(datasets_router)
    app.include_router(session_router)
    app.include_router(version_diff_router)
    app.include_router(verification_router)

    @app.middleware("http")
    async def trace(request: Request, call_next):
        start = perf_counter()
        request.state.request_id = uuid4().hex
        try:
            response = await call_next(request)
        except Exception as error:
            logger.error("unexpected_request_error", extra={"fields": {"type": type(error).__name__}})
            response = error_response(
                request,
                ErrorResponse(code="INTERNAL_ERROR", message="An unexpected error occurred."),
                500,
            )
        response.headers["X-Request-ID"] = request.state.request_id
        route = request.scope.get("route")
        logger.info(
            "request_completed",
            extra={"fields": {
                "method": request.method,
                "route": getattr(route, "path", None),
                "status": response.status_code,
                "request_id": request.state.request_id,
                "duration_ms": round((perf_counter() - start) * 1000, 2),
            }},
        )
        return response

    app.add_middleware(RequestRateLimit, requests_per_minute=config.requests_per_minute)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.allowed_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        expose_headers=["X-Request-ID", "Location", "X-Passage-Historical"],
    )

    @app.get("/healthz", tags=["health"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok")

    @app.get("/readyz", tags=["health"], responses={503: {"model": ErrorResponse}})
    def ready(request: Request) -> HealthResponse:
        try:
            with request.app.state.engine.connect() as connection:
                connection.execute(select(ProjectRow).limit(0))
            request.app.state.storage.initialize()
        except (SQLAlchemyError, OSError) as error:
            logger.warning("readiness_failed", extra={"fields": {"type": type(error).__name__}})
            raise unavailable() from None
        return HealthResponse(status="ready")

    return app


app = create_app()
