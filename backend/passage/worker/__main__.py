"""Keep the worker idle until a durable queue is implemented."""

import logging
import signal
from threading import Event
from types import FrameType

from passage.logging import configure_logging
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
    logger.info("worker_idle", extra={"fields": {"reason": "durable_queue_pending"}})
    while not stop.wait(1):
        pass
    logger.info("worker_stopped")


if __name__ == "__main__":
    main()
