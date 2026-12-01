"""Connections are opened lazily so process liveness survives a database outage."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from passage.settings import Settings


def make_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
