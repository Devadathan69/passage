"""Run PASSAGE MCP over stdio or Streamable HTTP."""

import argparse

import uvicorn
from sqlalchemy.orm import sessionmaker

from passage.api.limits import RequestRateLimit
from passage.application.access import require_project_access
from passage.application.errors import PassageError
from passage.application.projects import ProjectService
from passage.logging import configure_logging
from passage.persistence.database import make_engine
from passage.settings import Settings

from .server import authenticated_http, create_server, mcp_principal


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("stdio", "streamable-http"), default="stdio")
    args = parser.parse_args()
    settings = Settings()
    configure_logging(settings.log_level)
    if args.transport == "stdio":
        secret = settings.mcp_stdio_token.get_secret_value() or settings.app_secret.get_secret_value()
        try:
            mcp_principal.set(require_project_access(settings, f"Bearer {secret}" if secret else None))
        except PassageError as error:
            parser.exit(1, f"{error.response.message}\n")
    engine = make_engine(settings)
    try:
        server = create_server(ProjectService(sessionmaker(engine)), settings)
        if args.transport == "stdio":
            server.run(transport="stdio")
        else:
            uvicorn.run(
                RequestRateLimit(
                    authenticated_http(server.streamable_http_app(), settings),
                    requests_per_minute=settings.requests_per_minute,
                ),
                host=settings.mcp_host,
                port=settings.mcp_port,
                access_log=False,
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
