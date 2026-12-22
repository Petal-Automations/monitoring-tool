import uuid
from datetime import date, time
from typing import Annotated, ClassVar, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.core.schemas import Patch
from app.organizations.schemas import TimeZone

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


def _whole_minutes(value: time) -> time:
    if value.tzinfo or value.second or value.microsecond:
        raise ValueError("must be a local time in hours and minutes, such as 09:30")
    return value


LocalTime = Annotated[time, AfterValidator(_whole_minutes)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DepartmentIn(BaseModel):
    name: Name


class DepartmentOut(_Out):
    id: uuid.UUID
    name: str
    employee_count: int


class LocationIn(BaseModel):
    name: Name
    timezone: TimeZone


class LocationPatch(Patch):
    name: Name | None = None
    timezone: TimeZone | None = None


class LocationOut(_Out):
    id: uuid.UUID
    name: str
    timezone: str


class TeamIn(BaseModel):
    name: Name
    department_id: uuid.UUID | None = None
    lead_ids: Annotated[set[uuid.UUID], Field(max_length=20)] = set()


class TeamPatch(Patch):
    clearable: ClassVar[frozenset[str]] = frozenset({"department_id"})

    name: Name | None = None
    department_id: uuid.UUID | None = None
    lead_ids: Annotated[set[uuid.UUID], Field(max_length=20)] | None = None


class TeamLeadOut(BaseModel):
    employee_id: uuid.UUID
    full_name: str


class TeamOut(BaseModel):
    id: uuid.UUID
    name: str
    department_id: uuid.UUID | None
    department_name: str | None
    leads: list[TeamLeadOut]
    employee_count: int


class ScheduleDay(_Out):
    weekday: Annotated[int, Field(ge=0, le=6, description="0 is Monday")]
    start_time: LocalTime
    end_time: Annotated[
        LocalTime, Field(description="At or before the start time, the shift ends the next day")
    ]
    break_minutes: Annotated[int, Field(ge=0, le=240)] = 0


def _one_entry_per_day(days: list[ScheduleDay]) -> list[ScheduleDay]:
    if len({d.weekday for d in days}) != len(days):
        raise ValueError("each weekday can appear once")
    return days


Days = Annotated[
    list[ScheduleDay], Field(min_length=1, max_length=7), AfterValidator(_one_entry_per_day)
]
Grace = Annotated[int, Field(ge=0, le=120)]


class ScheduleIn(BaseModel):
    name: Name
    grace_minutes: Grace = 10
    days: Days


class SchedulePatch(Patch):
    name: Name | None = None
    grace_minutes: Grace | None = None
    days: Days | None = None
    # A schedule stops being the default only when another one takes over.
    is_default: Literal[True] | None = None


class ScheduleOut(_Out):
    id: uuid.UUID
    name: str
    is_default: bool
    grace_minutes: int
    days: list[ScheduleDay]


class HolidayIn(BaseModel):
    day: date
    name: Name
    location_id: uuid.UUID | None = None


class HolidayOut(BaseModel):
    id: uuid.UUID
    day: date
    name: str
    location_id: uuid.UUID | None
    location_name: str | None
