import uuid
from datetime import date, datetime
from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.auth.schemas import Email, NewPassword
from app.core.schemas import Patch
from app.structure.schemas import ScheduleDay

FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
JobTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]

EmployeeSort = Literal["full_name", "-full_name", "employee_code", "-hired_on"]
Access = Literal["none", "invited", "invitation_expired", "active"]


class EmployeeIn(BaseModel):
    full_name: FullName
    work_email: Email
    employee_code: Code | None = None
    job_title: JobTitle | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    schedule_id: uuid.UUID | None = None
    hired_on: date | None = None


class EmployeePatch(Patch):
    clearable: ClassVar[frozenset[str]] = frozenset(
        {
            "employee_code",
            "job_title",
            "department_id",
            "team_id",
            "location_id",
            "schedule_id",
            "hired_on",
        }
    )

    full_name: FullName | None = None
    work_email: Email | None = None
    employee_code: Code | None = None
    job_title: JobTitle | None = None
    department_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    location_id: uuid.UUID | None = None
    schedule_id: uuid.UUID | None = None
    hired_on: date | None = None
    # Deactivate with DELETE, which also ends access.
    status: Literal["active"] | None = None


class EmployeeOut(BaseModel):
    id: uuid.UUID
    full_name: str
    work_email: str
    employee_code: str | None
    job_title: str | None
    department_id: uuid.UUID | None
    department_name: str | None
    team_id: uuid.UUID | None
    team_name: str | None
    location_id: uuid.UUID | None
    location_name: str | None
    schedule_id: uuid.UUID | None
    schedule_name: str | None
    hired_on: date | None
    status: str
    erase_at: datetime | None
    access: Access


class ErasureIn(BaseModel):
    full_name: str


class InvitationIn(BaseModel):
    employee_id: uuid.UUID
    role_id: uuid.UUID


class InvitationOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    email: str
    role_name: str
    expires_at: datetime


InviteToken = Annotated[str, Field(min_length=20, max_length=200)]


class InvitationTokenIn(BaseModel):
    token: InviteToken


class InvitationPreview(BaseModel):
    organization_name: str
    email: str
    full_name: str
    has_account: bool


class AcceptInvitationIn(BaseModel):
    token: InviteToken
    # Needed only when the address has no account yet.
    password: NewPassword | None = None


class HolidayBrief(BaseModel):
    day: date
    name: str


class EmployeeDashboard(BaseModel):
    full_name: str
    work_email: str
    employee_code: str | None
    job_title: str | None
    department_name: str | None
    team_name: str | None
    team_leads: list[str]
    location_name: str | None
    timezone: str
    schedule_name: str
    schedule_days: list[ScheduleDay]
    today: date
    today_hours: ScheduleDay | None
    today_holiday: str | None
    upcoming_holidays: list[HolidayBrief]


class MonitoringStatus(BaseModel):
    monitoring_active: bool
    explanation: str
    data_collected: list[str]
    # The AI provider that gets numbers about employees, if the organization allows it.
    ai_provider: str | None
    privacy_contact_email: str | None
