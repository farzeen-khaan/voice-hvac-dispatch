"""Booking the last spot in a window from several callers at once.

Only meaningful on a database with real concurrent writers, so this runs when the
suite is pointed at Postgres (TEST_DATABASE_URL), as it is in CI.
"""

import threading
from datetime import date

import pytest

from app import config, services
from app.schemas import CustomerCreate, JobCreate
from tests.conftest import FROZEN_NOW, TEST_DATABASE_URL, VALID_CUSTOMER

pytestmark = pytest.mark.skipif(
    not (TEST_DATABASE_URL or "").startswith("postgres"),
    reason="needs Postgres (set TEST_DATABASE_URL)",
)

WINDOW = (date(2026, 12, 8), 10)
RACERS = 6


def test_only_one_caller_gets_the_last_spot(session_factory):
    with session_factory() as db:
        customer = services.create_customer(db, CustomerCreate(**VALID_CUSTOMER))
        job_ids = []
        for _ in range(config.TECHNICIANS - 1 + RACERS):
            job = services.create_job(
                db,
                JobCreate(
                    customer_id=customer.id,
                    issue_category="no_heat",
                    description="race test",
                    indoor_temp_f=62,
                ),
            )
            job_ids.append(job.id)
        # Fill all but one spot
        for job_id in job_ids[: config.TECHNICIANS - 1]:
            services.book_window(db, job_id, *WINDOW, FROZEN_NOW)

    racers = job_ids[config.TECHNICIANS - 1 :]
    barrier = threading.Barrier(len(racers))
    outcomes: list[str] = []

    def book(job_id):
        with session_factory() as db:
            barrier.wait()  # release every booking at the same instant
            try:
                services.book_window(db, job_id, *WINDOW, FROZEN_NOW)
                outcomes.append("booked")
            except services.Conflict:
                db.rollback()
                outcomes.append("full")

    threads = [threading.Thread(target=book, args=(j,)) for j in racers]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["booked"] + ["full"] * (RACERS - 1)
    with session_factory() as db:
        assert services._booked_count(db, services.Window(*WINDOW)) == config.TECHNICIANS


def test_same_phone_registered_twice_at_once_creates_one_customer(session_factory):
    barrier = threading.Barrier(RACERS)
    outcomes: list[str] = []

    def register():
        with session_factory() as db:
            barrier.wait()
            try:
                services.create_customer(db, CustomerCreate(**VALID_CUSTOMER))
                outcomes.append("created")
            except services.Conflict:
                outcomes.append("duplicate")

    threads = [threading.Thread(target=register) for _ in range(RACERS)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sorted(outcomes) == ["created"] + ["duplicate"] * (RACERS - 1)


def test_slow_query_is_cut_off_by_the_role_statement_timeout(engine):
    """Applies migration 0003's mechanism with a short limit and checks Postgres enforces
    it on new sessions."""
    import time

    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app.db import make_engine

    with engine.begin() as conn:
        conn.execute(text("ALTER ROLE CURRENT_USER SET statement_timeout = '200ms'"))
    fresh = make_engine(TEST_DATABASE_URL)  # new sessions pick up the role setting
    try:
        started = time.perf_counter()
        with pytest.raises(OperationalError, match="statement timeout"), fresh.begin() as conn:
            conn.execute(text("SELECT pg_sleep(5)"))
        assert time.perf_counter() - started < 2
    finally:
        fresh.dispose()
        with engine.begin() as conn:
            conn.execute(text("ALTER ROLE CURRENT_USER RESET statement_timeout"))
