import logging
import sys
from datetime import datetime

from app.core.runtime_state import RuntimeState


class RuntimeLogHandler(logging.Handler):
    def __init__(self, state: RuntimeState):
        super().__init__()
        self.state = state

    def emit(self, record: logging.LogRecord) -> None:
        try:
            line = self.format(record)
            self.state.add_log_sync(line)
        except Exception:
            pass


def configure_logging(level: str, state: RuntimeState) -> None:
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.setLevel(level)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    runtime_handler = RuntimeLogHandler(state)
    runtime_handler.setFormatter(formatter)

    root_logger.addHandler(console_handler)
    root_logger.addHandler(runtime_handler)
