from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.clock import get_now
from app.config import TIMEZONE
from app.db import Base, get_session
from app.main import app

# Tuesday 8 December 2026, 9:30am in Austin. Tests can move it via the `clock` fixture.
FROZEN_NOW = datetime(2026, 12, 8, 9, 30, tzinfo=TIMEZONE)


class Clock:
    def __init__(self):
        self.now = FROZEN_NOW


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def client(clock):
    # Fresh in-memory database per test; StaticPool keeps one connection so all
    # sessions in the test see the same data.
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    TestSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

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
