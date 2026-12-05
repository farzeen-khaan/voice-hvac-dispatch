"""Current time as a FastAPI dependency, so tests can freeze it."""

from datetime import UTC, datetime


def get_now() -> datetime:
    return datetime.now(UTC)
