"""Pydantic request and response models."""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, EmailStr, Field

from app.enums import EquipmentType, IssueCategory, JobStatus, Urgency
from app.validators import normalize_name, normalize_phone, normalize_state, normalize_zip

Name = Annotated[str, Field(min_length=1, max_length=50), AfterValidator(normalize_name)]
Phone = Annotated[str, AfterValidator(normalize_phone)]
State = Annotated[str, AfterValidator(normalize_state)]
Zip = Annotated[str, AfterValidator(normalize_zip)]
Street = Annotated[str, Field(min_length=3, max_length=200)]
City = Annotated[str, Field(min_length=2, max_length=100)]


class _In(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


# ---- customers ----------------------------------------------------------------


class CustomerCreate(_In):
    first_name: Name
    last_name: Name
    phone: Phone
    email: EmailStr | None = None
    street: Street
    unit: str | None = Field(default=None, max_length=50)
    city: City
    state: State
    zip_code: Zip


class CustomerUpdate(_In):
    """Partial update: only fields that are sent are changed."""

    first_name: Name | None = None
    last_name: Name | None = None
    phone: Phone | None = None
    email: EmailStr | None = None
    street: Street | None = None
    unit: str | None = Field(default=None, max_length=50)
    city: City | None = None
    state: State | None = None
    zip_code: Zip | None = None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    first_name: str
    last_name: str
    phone: str
    email: str | None
    street: str
    unit: str | None
    city: str
    state: str
    zip_code: str
    created_at: datetime
    updated_at: datetime


# ---- service jobs -------------------------------------------------------------


class JobCreate(_In):
    customer_id: str
    issue_category: IssueCategory
    equipment_type: EquipmentType = EquipmentType.UNKNOWN
    description: str = Field(min_length=3, max_length=1000)
    indoor_temp_f: int | None = Field(default=None, ge=0, le=130)
    vulnerable_occupants: bool = Field(
        default=False,
        description="Infants, elderly, or anyone with a medical condition in the home.",
    )


class JobStatusUpdate(_In):
    status: JobStatus


class BookingRequest(_In):
    date: date
    start_hour: int = Field(description="Window start in local 24h time, e.g. 10 for 10am-12pm")


class WindowOut(BaseModel):
    date: date
    start_hour: int
    end_hour: int
    label: str

    @classmethod
    def of(cls, w) -> "WindowOut":
        return cls(date=w.day, start_hour=w.start_hour, end_hour=w.end_hour, label=w.label)


class ServiceAreaOut(BaseModel):
    zip_code: str
    served: bool


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    equipment_type: EquipmentType
    issue_category: IssueCategory
    description: str
    indoor_temp_f: int | None
    vulnerable_occupants: bool
    urgency: Urgency
    triage_reasons: list[str]
    safety_instructions: str | None = None
    status: JobStatus
    window_date: date | None = None
    window_start: int | None = None
    window_label: str | None = None
    created_at: datetime
    updated_at: datetime
