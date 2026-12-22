import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from app.analytics.service import Scope


class ReportKind(StrEnum):
    ATTENDANCE = "attendance"
    WORKING_HOURS = "working_hours"
    ACTIVE_IDLE = "active_idle"
    OVERTIME = "overtime"
    APPLICATIONS = "applications"
    WEBSITES = "websites"
    TEAMS = "teams"
    DEPARTMENTS = "departments"
    SCREENSHOTS = "screenshots"
    DEVICES = "devices"
    SUBSCRIPTION = "subscription"


Format = Literal["csv", "pdf"]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")

    first_day: date
    last_day: date
    team_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    employee_id: uuid.UUID | None = None

    def scope(self) -> Scope:
        return Scope(**self.model_dump())


class ReportIn(Filters):
    kind: ReportKind
    format: Format

    @model_validator(mode="after")
    def _one_day_for_devices(self) -> Self:
        if self.kind == ReportKind.DEVICES and self.first_day != self.last_day:
            raise ValueError("the device report shows one moment, so it has no range of days")
        return self


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: ReportKind
    format: Format
    filters: Filters
    status: Literal["waiting", "running", "ready", "failed"]
    # Why it failed, such as "too_many_rows".
    error: str | None
    size_bytes: int | None
    row_count: int | None
    created_at: datetime
    finished_at: datetime | None
    # The file is deleted then.
    expires_at: datetime


class DownloadOut(BaseModel):
    # Works for one minute.
    url: str
