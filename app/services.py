"""Business rules. Both the REST API and (from Phase 2) the voice-tool webhook call
these functions, so a rule enforced here cannot be bypassed by either client.
"""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.enums import JOB_TRANSITIONS, JobStatus, Urgency
from app.models import Customer, ServiceJob
from app.schemas import CustomerCreate, CustomerUpdate, JobCreate
from app.triage import triage


class NotFound(Exception):
    pass


class Conflict(Exception):
    pass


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
    db.commit()
    return customer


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
    db.commit()
    return customer


def delete_customer(db: Session, customer_id: str) -> None:
    """Soft delete: job history stays intact for reporting."""
    customer = get_customer(db, customer_id)
    customer.deleted_at = datetime.now(UTC)
    db.commit()


# ---- service jobs -------------------------------------------------------------


def create_job(db: Session, data: JobCreate) -> ServiceJob:
    """Create a job. Urgency is decided here by app.triage, never by the client."""
    get_customer(db, data.customer_id)
    result = triage(data.issue_category, data.indoor_temp_f, data.vulnerable_occupants)
    job = ServiceJob(**data.model_dump(), urgency=result.urgency, triage_reasons=result.reasons)
    db.add(job)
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
