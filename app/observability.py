"""One structured JSON log line per HTTP request and per voice tool call.

Each line carries duration and the number of SQL statements, so "why was that call
slow?" is a log search: filter by call_id, sort by ms, look at queries.
"""

import json
import logging
import sys
import time
from contextvars import ContextVar
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine

log = logging.getLogger("hvac")

# A mutable dict, not a counter value: sync routes run in a copied context on a
# worker thread, and both sides must see the same object.
_stats: ContextVar[dict[str, int] | None] = ContextVar("request_stats", default=None)


@event.listens_for(Engine, "before_cursor_execute")
def _count_query(*_args) -> None:
    stats = _stats.get()
    if stats is not None:
        stats["queries"] += 1


class Span:
    """Measures time and SQL statements for a block: `with Span() as s: ...; s.ms`."""

    def __enter__(self) -> "Span":
        self._outer = _stats.get()
        self._own = {"queries": 0}
        self._token = _stats.set(self._own)
        self._start = time.perf_counter()
        return self

    def __exit__(self, *exc) -> None:
        self.ms = round((time.perf_counter() - self._start) * 1000, 1)
        self.queries = self._own["queries"]
        _stats.reset(self._token)
        if self._outer is not None:  # nested span: roll counts up into the outer one
            self._outer["queries"] += self.queries


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {"level": record.levelname.lower(), "event": record.getMessage()}
        line.update(getattr(record, "fields", {}))
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def configure_logging() -> None:
    if log.handlers:  # idempotent across reloads
        return
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    log.propagate = False


def emit(event_name: str, **fields: Any) -> None:
    log.info(event_name, extra={"fields": fields})
