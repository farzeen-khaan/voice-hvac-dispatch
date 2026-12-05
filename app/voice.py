"""Webhook for the phone agent's tool calls (Vapi "tool-calls" server messages).

The agent is treated as an untrusted client: every tool goes through app.services,
the same rules as the REST API. Failures come back as short sentences the agent can
say or act on, never as stack traces or HTTP codes.

Vapi contract: always answer HTTP 200 with {"results": [{"toolCallId", "result" | "error"}]},
where result/error are plain strings.
"""

import inspect
import json
import os
from collections.abc import Callable
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException
from pydantic import ValidationError
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.orm import Session

from app import services
from app.clock import get_now
from app.db import get_session
from app.enums import Urgency
from app.models import Customer, ServiceJob, ToolCallRecord
from app.observability import Span, emit
from app.scheduling import in_service_area
from app.schemas import BookingRequest, CustomerCreate, CustomerUpdate, JobCreate
from app.security import secret_matches
from app.validators import normalize_phone, normalize_zip

router = APIRouter(prefix="/voice", tags=["voice"])

MAX_WINDOWS_OFFERED = 3
# Tools that change data. A repeated delivery of one of these must not act twice.
WRITE_TOOLS = frozenset({"save_customer", "create_service_request", "book_window"})
SYSTEM_SLOW = (
    "The booking system is not responding right now. Apologise, make sure you have the "
    "caller's phone number, and tell them the office will call back shortly to finish."
)
IN_PROGRESS = "This request is still being processed. Wait a moment, then check before retrying."
NOT_CONFIRMED = (
    "Not saved. Read every detail back to the caller and get a clear yes, "
    "then call this tool again with caller_confirmed set to true."
)


class ToolError(Exception):
    """A failure message meant for the agent to act on."""


def verify_secret(
    x_vapi_secret: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> None:
    secret = os.getenv("VAPI_WEBHOOK_SECRET")
    if not secret:
        return  # local development; check_production_config requires it in production
    supplied = x_vapi_secret or (authorization or "").removeprefix("Bearer ").strip()
    if not secret_matches(supplied, secret):
        raise HTTPException(401, "invalid webhook secret")


# ---- result shaping -----------------------------------------------------------


def _customer(c: Customer) -> dict[str, Any]:
    unit = f" {c.unit}" if c.unit else ""
    return {
        "customer_id": c.id,
        "name": f"{c.first_name} {c.last_name}",
        "phone": c.phone,
        "service_address": f"{c.street}{unit}, {c.city}, {c.state} {c.zip_code}",
        "in_service_area": in_service_area(c.zip_code),
    }


def _job(j: ServiceJob) -> dict[str, Any]:
    return {
        "job_id": j.id,
        "issue": j.issue_category.value,
        "urgency": j.urgency.value,
        "status": j.status.value,
        "arrival_window": j.window_label,
    }


def _windows(db: Session, job_id: str, now: datetime) -> list[dict[str, Any]]:
    return [
        {"date": w.day.isoformat(), "start_hour": w.start_hour, "say": w.label}
        for w in services.available_windows(db, job_id, now)[:MAX_WINDOWS_OFFERED]
    ]


def _validation_message(exc: ValidationError) -> str:
    parts = []
    for err in exc.errors():
        field = ".".join(str(p) for p in err["loc"]) or "input"
        msg = err["msg"].removeprefix("Value error, ")
        parts.append(f"{field}: {msg}")
    return "Please re-ask the caller for: " + "; ".join(parts)


# ---- tools --------------------------------------------------------------------


def lookup_customer(db: Session, now: datetime, phone: str) -> dict:
    try:
        phone = normalize_phone(phone)
    except ValueError as exc:
        raise ToolError(f"Please re-ask the caller for: phone: {exc}") from exc
    customer = services.find_customer_by_phone(db, phone)
    if customer is None:
        return {"found": False}
    open_jobs = [_job(j) for j in services.open_jobs(db, customer.id)]
    return {"found": True, "customer": _customer(customer), "open_jobs": open_jobs}


def check_service_area(db: Session, now: datetime, zip_code: str) -> dict:
    try:
        zip_code = normalize_zip(zip_code)
    except ValueError as exc:
        raise ToolError(f"Please re-ask the caller for: zip_code: {exc}") from exc
    return {"zip_code": zip_code, "served": in_service_area(zip_code)}


def save_customer(
    db: Session,
    now: datetime,
    caller_confirmed: bool = False,
    customer_id: str | None = None,
    **fields: Any,
) -> dict:
    if not caller_confirmed:
        raise ToolError(NOT_CONFIRMED)
    if customer_id:
        customer = services.update_customer(db, customer_id, CustomerUpdate(**fields))
    else:
        customer = services.create_customer(db, CustomerCreate(**fields))
    return {"saved": True, "customer": _customer(customer)}


def create_service_request(
    db: Session, now: datetime, caller_confirmed: bool = False, **fields: Any
) -> dict:
    if not caller_confirmed:
        raise ToolError(NOT_CONFIRMED)
    job = services.create_job(db, JobCreate(**fields))
    result: dict[str, Any] = {
        "job_id": job.id,
        "urgency": job.urgency.value,
        "safety_instructions": job.safety_instructions,
    }
    if job.urgency is Urgency.EMERGENCY:
        result["next_step"] = (
            "Read safety_instructions to the caller word for word if present, then tell "
            "them a technician is being dispatched now and will call on the way."
        )
    else:
        windows = _windows(db, job.id, now)
        result["available_windows"] = windows
        result["next_step"] = (
            "Offer these arrival windows and book the one the caller picks."
            if windows
            else "No windows are open. Tell the caller the office will call them back today."
        )
    return result


def get_available_windows(db: Session, now: datetime, job_id: str) -> dict:
    return {"available_windows": _windows(db, job_id, now)}


def book_window(db: Session, now: datetime, job_id: str, date: str, start_hour: int) -> dict:
    booking = BookingRequest(date=date, start_hour=start_hour)
    job = services.book_window(db, job_id, booking.date, booking.start_hour, now)
    return {"booked": True, "job": _job(job)}


TOOLS: dict[str, Callable[..., dict]] = {
    f.__name__: f
    for f in (
        lookup_customer,
        check_service_area,
        save_customer,
        create_service_request,
        get_available_windows,
        book_window,
    )
}


def run_tool(db: Session, now: datetime, name: str, arguments: dict) -> dict:
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"Unknown tool {name!r}.")
    try:
        inspect.signature(tool).bind(db, now, **arguments)
    except TypeError as exc:  # missing or unexpected argument names
        raise ToolError(f"Bad arguments for {name}: {exc}") from exc
    try:
        return tool(db, now, **arguments)
    except ValidationError as exc:
        raise ToolError(_validation_message(exc)) from exc
    except (services.NotFound, services.Conflict, services.InvalidRequest) as exc:
        msg = str(exc)
        raise ToolError(msg[:1].upper() + msg[1:] + ".") from exc
    except OperationalError as exc:  # database unreachable or statement timeout
        db.rollback()
        raise ToolError(SYSTEM_SLOW) from exc


def execute(db: Session, now: datetime, call_id: str, name: str, arguments: dict) -> str:
    """Run a tool and return its result as the JSON string the platform expects.

    Write tools run at most once per toolCallId: the first delivery claims the id
    (primary-key insert), a repeat gets the stored result back.
    """
    if name not in WRITE_TOOLS or not call_id:
        return json.dumps(run_tool(db, now, name, arguments))

    claim = ToolCallRecord(tool_call_id=call_id, tool=name)  # keep a strong reference
    db.add(claim)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        previous = db.get(ToolCallRecord, call_id)
        if previous is not None and previous.result is not None:
            return previous.result
        raise ToolError(IN_PROGRESS) from None
    except OperationalError as exc:
        db.rollback()
        raise ToolError(SYSTEM_SLOW) from exc

    try:
        result = json.dumps(run_tool(db, now, name, arguments))
    except Exception:
        # Failed calls change nothing, so release the claim: a corrected retry may run.
        db.rollback()
        try:
            db.execute(delete(ToolCallRecord).where(ToolCallRecord.tool_call_id == call_id))
            db.commit()
        except SQLAlchemyError:
            db.rollback()
        raise

    claim.result = result
    db.commit()
    return result


# ---- endpoint -----------------------------------------------------------------


@router.post("/tools", dependencies=[Depends(verify_secret)])
def tool_calls(
    payload: dict = Body(...),
    db: Session = Depends(get_session),
    now: datetime = Depends(get_now),
):
    message = payload.get("message") or {}
    if message.get("type") != "tool-calls":
        return {}  # other server messages are acknowledged and ignored for now

    call_id = (message.get("call") or {}).get("id")
    results = []
    for call in message.get("toolCallList") or []:
        fn = call.get("function") or {}
        args = fn.get("arguments") or {}
        name = fn.get("name", "")
        entry: dict[str, str] = {"toolCallId": call.get("id", "")}
        with Span() as span:
            try:
                if isinstance(args, str):
                    args = json.loads(args or "{}")
                entry["result"] = execute(db, now, entry["toolCallId"], name, args)
            except ToolError as exc:
                entry["error"] = str(exc)
            except json.JSONDecodeError:
                entry["error"] = "Arguments were not valid JSON."
        # Never log arguments or results: they hold callers' names, phones and addresses.
        emit(
            "tool_call",
            call_id=call_id,
            tool_call_id=entry["toolCallId"],
            tool=name,
            ok="error" not in entry,
            ms=span.ms,
            queries=span.queries,
        )
        results.append(entry)
    return {"results": results}
