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
