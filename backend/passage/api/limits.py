"""A process-wide request budget for public API and MCP runtimes."""

from math import ceil
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from passage.contracts.common import ErrorResponse


class RequestRateLimit:
    def __init__(self, app: ASGIApp, requests_per_minute: int) -> None:
        self.app = app
        self.requests_per_minute = requests_per_minute
        self.available = float(requests_per_minute)
        self.updated = monotonic()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            not self.requests_per_minute or scope["type"] != "http"
            or scope["path"] in {"/healthz", "/readyz"}
        ):
            await self.app(scope, receive, send)
            return
        now = monotonic()
        rate = self.requests_per_minute / 60
        self.available = min(self.requests_per_minute, self.available + (now - self.updated) * rate)
        self.updated = now
        if self.available < 1:
            error = ErrorResponse(code="HTTP_ERROR", message="The request budget has been reached.")
            response = JSONResponse(
                error.model_dump(mode="json"), status_code=429,
                headers={"Retry-After": str(ceil((1 - self.available) / rate))},
            )
            await response(scope, receive, send)
            return
        self.available -= 1
        await self.app(scope, receive, send)
