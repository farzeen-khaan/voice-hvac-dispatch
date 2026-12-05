import os
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.clock import get_now
from app.config import TIMEZONE
from app.db import Base, get_session, make_engine
from app.main import app

# Tuesday 8 December 2026, 9:30am in Austin. Tests can move it via the `clock` fixture.
FROZEN_NOW = datetime(2026, 12, 8, 9, 30, tzinfo=TIMEZONE)


class Clock:
    def __init__(self):
        self.now = FROZEN_NOW


@pytest.fixture
def clock():
    return Clock()


# Tests run on in-memory SQLite by default. Set TEST_DATABASE_URL to run the same suite
# on Postgres (CI does both).
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")


@pytest.fixture
def engine():
    if TEST_DATABASE_URL:
        eng = make_engine(TEST_DATABASE_URL)
        Base.metadata.drop_all(eng)
    else:
        # StaticPool keeps one connection so every session sees the same in-memory DB.
        eng = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    Base.metadata.create_all(eng)
    yield eng
    Base.metadata.drop_all(eng)
    eng.dispose()


class QueryCounter:
    """Counts SQL statements sent to the database, so tests can enforce query budgets."""

    def __init__(self, engine):
        self.count = 0
        event.listen(engine, "before_cursor_execute", self._on_execute)

    def _on_execute(self, *args):
        self.count += 1

    def reset(self):
        self.count = 0


@pytest.fixture
def queries(engine):
    return QueryCounter(engine)


@pytest.fixture
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def client(clock, session_factory):
    TestSession = session_factory

    def override():
        session = TestSession()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_session] = override
    app.dependency_overrides[get_now] = lambda: clock.now
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


VALID_CUSTOMER = {
    "first_name": "Maria",
    "last_name": "Lopez",
    "phone": "(512) 555-0199",
    "email": "maria@example.com",
    "street": "1200 Oak Ridge Dr",
    "city": "Austin",
    "state": "tx",
    "zip_code": "78704",
}


@pytest.fixture
def customer(client):
    r = client.post("/customers", json=VALID_CUSTOMER)
    assert r.status_code == 201, r.text
    return r.json()
