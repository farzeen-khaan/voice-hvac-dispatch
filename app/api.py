"""REST routes. Thin layer: parse input, call app.services, map domain errors to HTTP."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app import services
from app.clock import get_now
from app.db import get_session
from app.enums import JobStatus, Urgency
from app.scheduling import in_service_area
from app.schemas import (
    BookingRequest,
    CustomerCreate,
    CustomerOut,
    CustomerUpdate,
    JobCreate,
    JobOut,
    JobStatusUpdate,
    ServiceAreaOut,
    WindowOut,
)
from app.security import require_api_key
from app.validators import normalize_phone, normalize_zip

# Every REST route requires the API key; /health and /voice/* are mounted separately.
router = APIRouter(dependencies=[Depends(require_api_key)])


_DOMAIN_ERRORS = (services.NotFound, services.Conflict, services.InvalidRequest)


def _http(exc: Exception) -> HTTPException:
    if isinstance(exc, services.NotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, services.Conflict):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    if isinstance(exc, services.InvalidRequest):
        return HTTPException(422, str(exc))
    raise exc


# ---- service area -------------------------------------------------------------


@router.get("/service-area/{zip_code}", response_model=ServiceAreaOut, tags=["scheduling"])
def check_service_area(zip_code: str):
    try:
        zip_code = normalize_zip(zip_code)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ServiceAreaOut(zip_code=zip_code, served=in_service_area(zip_code))


# ---- customers ----------------------------------------------------------------


@router.get("/customers", response_model=list[CustomerOut], tags=["customers"])
def list_customers(
    phone: str | None = Query(None, description="Any common US format; normalised server-side"),
    last_name: str | None = None,
    db: Session = Depends(get_session),
):
    if phone:
        try:
            phone = normalize_phone(phone)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    return services.list_customers(db, phone=phone, last_name=last_name)


@router.post(
    "/customers",
    response_model=CustomerOut,
    status_code=status.HTTP_201_CREATED,
    tags=["customers"],
)
def create_customer(body: CustomerCreate, db: Session = Depends(get_session)):
    try:
        return services.create_customer(db, body)
    except services.Conflict as exc:
        raise _http(exc) from exc


@router.get("/customers/{customer_id}", response_model=CustomerOut, tags=["customers"])
def get_customer(customer_id: str, db: Session = Depends(get_session)):
    try:
        return services.get_customer(db, customer_id)
    except services.NotFound as exc:
        raise _http(exc) from exc


@router.patch("/customers/{customer_id}", response_model=CustomerOut, tags=["customers"])
def update_customer(customer_id: str, body: CustomerUpdate, db: Session = Depends(get_session)):
    try:
        return services.update_customer(db, customer_id, body)
    except (services.NotFound, services.Conflict) as exc:
        raise _http(exc) from exc


@router.delete(
    "/customers/{customer_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["customers"]
)
def delete_customer(customer_id: str, db: Session = Depends(get_session)):
    try:
        services.delete_customer(db, customer_id)
    except services.NotFound as exc:
        raise _http(exc) from exc


# ---- service jobs -------------------------------------------------------------


@router.post("/jobs", response_model=JobOut, status_code=status.HTTP_201_CREATED, tags=["jobs"])
def create_job(body: JobCreate, db: Session = Depends(get_session)):
    try:
        return services.create_job(db, body)
    except _DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


@router.get("/jobs/{job_id}/windows", response_model=list[WindowOut], tags=["scheduling"])
def available_windows(
    job_id: str, db: Session = Depends(get_session), now: datetime = Depends(get_now)
):
    """Arrival windows this job can be booked into, given its urgency and current capacity."""
    try:
        return [WindowOut.of(w) for w in services.available_windows(db, job_id, now)]
    except _DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


@router.post("/jobs/{job_id}/book", response_model=JobOut, tags=["scheduling"])
def book_window(
    job_id: str,
    body: BookingRequest,
    db: Session = Depends(get_session),
    now: datetime = Depends(get_now),
):
    try:
        return services.book_window(db, job_id, body.date, body.start_hour, now)
    except _DOMAIN_ERRORS as exc:
        raise _http(exc) from exc


@router.get("/jobs", response_model=list[JobOut], tags=["jobs"])
def list_jobs(
    customer_id: str | None = None,
    status_: JobStatus | None = Query(None, alias="status"),
    urgency: Urgency | None = None,
    db: Session = Depends(get_session),
):
    return services.list_jobs(db, customer_id=customer_id, status=status_, urgency=urgency)


@router.get("/jobs/{job_id}", response_model=JobOut, tags=["jobs"])
def get_job(job_id: str, db: Session = Depends(get_session)):
    try:
        return services.get_job(db, job_id)
    except services.NotFound as exc:
        raise _http(exc) from exc


@router.patch("/jobs/{job_id}/status", response_model=JobOut, tags=["jobs"])
def change_job_status(job_id: str, body: JobStatusUpdate, db: Session = Depends(get_session)):
    try:
        return services.change_job_status(db, job_id, body.status)
    except (services.NotFound, services.Conflict) as exc:
        raise _http(exc) from exc
