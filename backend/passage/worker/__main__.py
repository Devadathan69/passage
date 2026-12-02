"""Process durable PostgreSQL jobs until the worker is stopped."""

import logging
import signal
from threading import Event
from types import FrameType

from sqlalchemy.exc import DBAPIError, TimeoutError
from sqlalchemy.orm import sessionmaker

from passage.application.jobs import run_one
from passage.application.workflow import Workflow
from passage.logging import configure_logging
from passage.persistence.database import make_engine
from passage.settings import Settings


def main() -> None:
    settings = Settings()
    configure_logging(settings.log_level)
    logger = logging.getLogger("passage.worker")
    stop = Event()

    def request_stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    engine = make_engine(settings)
    workflow = Workflow(sessionmaker(engine), settings)
    logger.info("worker_started")
    try:
        while not stop.is_set():
            try:
                if not run_one(workflow):
                    stop.wait(0.5)
            except (DBAPIError, TimeoutError) as error:
                logger.warning("worker_database_unavailable", extra={"fields": {"type": type(error).__name__}})
                stop.wait(2)
    finally:
        engine.dispose()
        logger.info("worker_stopped")


if __name__ == "__main__":
    main()
