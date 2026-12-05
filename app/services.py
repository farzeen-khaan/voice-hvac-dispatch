"""Business rules. Both the REST API and (from Phase 2) the voice-tool webhook call
these functions, so a rule enforced here cannot be bypassed by either client.
"""

from datetime import UTC, date, datetime

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config
from app.enums import JOB_TRANSITIONS, JobStatus, Urgency
from app.models import Customer, ServiceJob
from app.scheduling import Window, candidate_windows, in_service_area
from app.schemas import CustomerCreate, CustomerUpdate, JobCreate
from app.triage import triage


class NotFound(Exception):
    pass


class Conflict(Exception):
    """The request is valid but clashes with current state (duplicate, full, wrong status)."""


class InvalidRequest(Exception):
    """The request breaks a business rule (outside service area, window not offered)."""


# ---- customers ----------------------------------------------------------------


def _active_customers():
    return select(Customer).where(Customer.deleted_at.is_(None))


def get_customer(db: Session, customer_id: str) -> Customer:
    customer = db.scalar(_active_customers().where(Customer.id == customer_id))
    if customer is None:
        raise NotFound(f"customer {customer_id} not found")
    return customer


def find_customer_by_phone(db: Session, phone: str) -> Customer | None:
    """`phone` must already be normalised (10 digits)."""
    return db.scalar(_active_customers().where(Customer.phone == phone))


def list_customers(db: Session, phone: str | None = None, last_name: str | None = None):
    query = _active_customers().order_by(Customer.last_name, Customer.first_name)
    if phone:
        query = query.where(Customer.phone == phone)
    if last_name:
        query = query.where(Customer.last_name.ilike(last_name))
    return list(db.scalars(query))


def create_customer(db: Session, data: CustomerCreate) -> Customer:
    # One active record per phone number: a returning caller is updated, not duplicated.
    if find_customer_by_phone(db, data.phone):
        raise Conflict(f"a customer with phone {data.phone} already exists")
    customer = Customer(**data.model_dump())
    db.add(customer)
    _commit_unique_phone(db, data.phone)
    return customer


def _commit_unique_phone(db: Session, phone: str) -> None:
    """Commit, turning the database's one-active-customer-per-phone index into a Conflict.

    The check above gives a friendly early answer; this catches the case it can't: two
    calls registering the same number at the same moment.
    """
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise Conflict(f"a customer with phone {phone} already exists") from exc


def update_customer(db: Session, customer_id: str, data: CustomerUpdate) -> Customer:
    customer = get_customer(db, customer_id)
    changes = data.model_dump(exclude_unset=True)
    new_phone = changes.get("phone")
    if new_phone and new_phone != customer.phone:
        other = find_customer_by_phone(db, new_phone)
        if other and other.id != customer.id:
            raise Conflict(f"a customer with phone {new_phone} already exists")
    for field, value in changes.items():
        setattr(customer, field, value)
    _commit_unique_phone(db, customer.phone)
    return customer


def delete_customer(db: Session, customer_id: str) -> None:
    """Soft delete: job history stays intact for reporting."""
    customer = get_customer(db, customer_id)
    customer.deleted_at = datetime.now(UTC)
    db.commit()


# ---- service jobs -------------------------------------------------------------


def create_job(db: Session, data: JobCreate) -> ServiceJob:
    """Create a job. Urgency is decided here by app.triage, never by the client.

    Emergencies skip booking and are dispatched immediately.
    """
    customer = get_customer(db, data.customer_id)
    if not in_service_area(customer.zip_code):
        raise InvalidRequest(f"ZIP {customer.zip_code} is outside our service area")
    result = triage(data.issue_category, data.indoor_temp_f, data.vulnerable_occupants)
    job = ServiceJob(**data.model_dump(), urgency=result.urgency, triage_reasons=result.reasons)
    if job.urgency is Urgency.EMERGENCY:
        job.status = JobStatus.DISPATCHED
    db.add(job)
    db.commit()
    return job


def _booked_count(db: Session, window: Window) -> int:
    return db.scalar(
        select(func.count())
        .select_from(ServiceJob)
        .where(
            ServiceJob.window_date == window.day,
            ServiceJob.window_start == window.start_hour,
            ServiceJob.status != JobStatus.CANCELLED,
        )
    )


def _lock_window(db: Session, window: Window) -> None:
    """Hold a per-window lock until this transaction commits or rolls back.

    Postgres: a transaction-scoped advisory lock keyed on the window, e.g. 2026120810
    for 8 Dec 2026 at 10am. A second booking for the same window waits here, then
    sees the first booking when it counts. SQLite already serialises writers, so
    there's nothing to do.
    """
    if db.get_bind().dialect.name != "postgresql":
        return
    key = int(window.day.strftime("%Y%m%d")) * 100 + window.start_hour
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})


def _booked_counts(db: Session, windows: list[Window]) -> dict[tuple[date, int], int]:
    """Bookings per window for every window in the list, in a single query.

    Counting window by window costs one round trip each: 62 for a 14-day routine
    horizon. On a hosted database that is audible silence on a call.
    """
    if not windows:
        return {}
    rows = db.execute(
        select(ServiceJob.window_date, ServiceJob.window_start, func.count())
        .where(
            ServiceJob.window_date.between(windows[0].day, windows[-1].day),
            ServiceJob.status != JobStatus.CANCELLED,
        )
        .group_by(ServiceJob.window_date, ServiceJob.window_start)
    )
    return {(day, start): n for day, start, n in rows}


def available_windows(db: Session, job_id: str, now: datetime) -> list[Window]:
    """Windows this job may be booked into right now, with free capacity."""
    job = get_job(db, job_id)
    candidates = candidate_windows(job.urgency, now)
    booked = _booked_counts(db, candidates)
    return [w for w in candidates if booked.get((w.day, w.start_hour), 0) < config.TECHNICIANS]


def open_jobs(db: Session, customer_id: str) -> list[ServiceJob]:
    """Jobs still in progress for a customer, filtered in SQL rather than loading history."""
    return list(
        db.scalars(
            select(ServiceJob)
            .where(
                ServiceJob.customer_id == customer_id,
                ServiceJob.status.in_((JobStatus.NEW, JobStatus.SCHEDULED, JobStatus.DISPATCHED)),
            )
            .order_by(ServiceJob.created_at.desc())
        )
    )


def book_window(db: Session, job_id: str, day: date, start_hour: int, now: datetime) -> ServiceJob:
    job = get_job(db, job_id)
    if job.urgency is Urgency.EMERGENCY:
        raise Conflict("emergency jobs are dispatched immediately, not booked")
    if job.status is not JobStatus.NEW:
        raise Conflict(f"job is already {job.status.value}")

    window = Window(day, start_hour)
    if window not in candidate_windows(job.urgency, now):
        raise InvalidRequest(f"{window.label} is not available for {job.urgency.value} jobs")
    # Two callers can race for the last spot. Serialise bookings per window, then
    # re-count before writing.
    _lock_window(db, window)
    if _booked_count(db, window) >= config.TECHNICIANS:
        raise Conflict(f"{window.label} is fully booked")

    job.window_date, job.window_start = day, start_hour
    job.status = JobStatus.SCHEDULED
    db.commit()
    return job


def get_job(db: Session, job_id: str) -> ServiceJob:
    job = db.get(ServiceJob, job_id)
    if job is None:
        raise NotFound(f"job {job_id} not found")
    return job


def list_jobs(
    db: Session,
    customer_id: str | None = None,
    status: JobStatus | None = None,
    urgency: Urgency | None = None,
):
    query = select(ServiceJob).order_by(ServiceJob.created_at.desc())
    if customer_id:
        query = query.where(ServiceJob.customer_id == customer_id)
    if status:
        query = query.where(ServiceJob.status == status)
    if urgency:
        query = query.where(ServiceJob.urgency == urgency)
    return list(db.scalars(query))


def change_job_status(db: Session, job_id: str, new_status: JobStatus) -> ServiceJob:
    job = get_job(db, job_id)
    if new_status not in JOB_TRANSITIONS[job.status]:
        raise Conflict(f"cannot move job from {job.status.value} to {new_status.value}")
    job.status = new_status
    db.commit()
    return job
