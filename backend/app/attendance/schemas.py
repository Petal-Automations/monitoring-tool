import uuid
from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints, model_validator

Status = Literal["present", "absent", "leave", "holiday", "day_off", "expected"]


class AttendanceDay(BaseModel):
    """One employee on one working day.

    Attendance is the time from the first to the last activity. Active, idle and break time are
    parts of it, and what is left is time in which the computer reported nothing.
    """

    employee_id: uuid.UUID
    employee_name: str
    day: date
    # The employee's time zone, in which the times are meant to be shown.
    timezone: str
    status: Status
    holiday: str | None
    first_in: datetime | None
    last_out: datetime | None
    attendance_seconds: int
    active_seconds: int
    idle_seconds: int
    break_seconds: int
    late_seconds: int
    # Active and idle time. For a corrected day, attendance without breaks.
    worked_seconds: int
    # The shift without its planned break, or 0 on a day off, a holiday or leave.
    planned_seconds: int
    overtime_seconds: int
    adjustment_reason: str | None
    # Whether this working day runs now. A night shift belongs to the day on which it began.
    is_current: bool


class AttendanceSummary(BaseModel):
    day: date
    present: int = 0
    late: int = 0
    absent: int = 0
    leave: int = 0
    holiday: int = 0
    day_off: int = 0
    expected: int = 0
    # Of everyone who is present, together.
    attendance_seconds: int = 0
    active_seconds: int = 0
    idle_seconds: int = 0
    break_seconds: int = 0


class AdjustmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    day: date
    first_in: AwareDatetime
    last_out: AwareDatetime
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)]


class LeaveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    employee_id: uuid.UUID
    first_day: date
    last_day: date
    kind: Literal["paid", "unpaid"] = "paid"

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if not 0 <= (self.last_day - self.first_day).days < 366:
            raise ValueError("the last day must follow the first, within one year")
        return self


class LeaveOut(LeaveIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    employee_name: str
