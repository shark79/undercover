"""Count the OpenAI client's own retries, which no response reports."""

import logging

LOGGER = "openai._base_client"
PREFIX = "Retrying request"


class Counter(logging.Handler):
    """Counts the client's "Retrying request" log lines."""

    def __init__(self) -> None:
        super().__init__()
        self.retries = 0

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage().startswith(PREFIX):
            self.retries += 1


_counter = Counter()


def install() -> None:
    """Start counting. The client logs a retry at INFO, and its logger is at WARNING."""
    log = logging.getLogger(LOGGER)
    log.setLevel(logging.INFO)
    if _counter not in log.handlers:
        log.addHandler(_counter)


def reset() -> None:
    """Zero the count."""
    _counter.retries = 0


def count() -> int:
    """Return the retries counted since the last reset."""
    return _counter.retries
