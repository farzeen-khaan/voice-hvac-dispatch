"""SQLAlchemy ORM models."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.enums import EquipmentType, IssueCategory, JobStatus, Urgency
from app.scheduling import Window
from app.triage import SAFETY_INSTRUCTIONS


def _new_id() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


def _enum(cls):
    # Store the enum *value* ("no_heat"), not the member name ("NO_HEAT").
    return Enum(cls, values_callable=lambda e: [m.value for m in e], native_enum=False)


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    first_name: Mapped[str] = mapped_column(String(50))
    last_name: Mapped[str] = mapped_column(String(50))
    phone: Mapped[str] = mapped_column(String(10), index=True)
    email: Mapped[str | None] = mapped_column(String(254))

    # Service address: where the technician goes.
    street: Mapped[str] = mapped_column(String(200))
    unit: Mapped[str | None] = mapped_column(String(50))
    city: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(2))
    zip_code: Mapped[str] = mapped_column(String(10))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    jobs: Mapped[list["ServiceJob"]] = relationship(
        back_populates="customer", order_by="ServiceJob.created_at.desc()"
    )


class ServiceJob(Base):
    __tablename__ = "service_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)

    equipment_type: Mapped[EquipmentType] = mapped_column(_enum(EquipmentType))
    issue_category: Mapped[IssueCategory] = mapped_column(_enum(IssueCategory))
    description: Mapped[str] = mapped_column(Text)
    indoor_temp_f: Mapped[int | None] = mapped_column(Integer)
    vulnerable_occupants: Mapped[bool] = mapped_column(Boolean, default=False)

    # Set by app.triage at creation time, never by the client.
    urgency: Mapped[Urgency] = mapped_column(_enum(Urgency), index=True)
    triage_reasons: Mapped[list[str]] = mapped_column(JSON, default=list)

    status: Mapped[JobStatus] = mapped_column(_enum(JobStatus), default=JobStatus.NEW, index=True)

    # Booked arrival window (local business time). Empty until booked; emergencies
    # are dispatched without one.
    window_date: Mapped[date | None] = mapped_column(Date, index=True)
    window_start: Mapped[int | None] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )

    customer: Mapped[Customer] = relationship(back_populates="jobs")

    @property
    def safety_instructions(self) -> str | None:
        """What the caller must be told before anything else, for hazard categories."""
        return SAFETY_INSTRUCTIONS.get(self.issue_category)

    @property
    def window_label(self) -> str | None:
        if self.window_date is None or self.window_start is None:
            return None
        return Window(self.window_date, self.window_start).label
