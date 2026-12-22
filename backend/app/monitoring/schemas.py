import re
import uuid
from datetime import datetime, timedelta
from typing import Annotated, ClassVar, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.core.moment import ComputerTime
from app.core.schemas import Patch
from app.monitoring.models import ActivityKind, UsageKind

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Minutes = Annotated[int, Field(ge=1, le=60)]
ScreenshotSeconds = Annotated[int, Field(ge=60, le=3600)]
KeepDays = Annotated[int, Field(ge=1, le=365)]
_DOMAIN = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9-]{1,63}$")
_PROGRAM = re.compile(r"^[^\\/:*?\"<>|\x00-\x1f]{1,96}\.exe$")


def _domain(value: str) -> str:
    value = value.strip().lower().rstrip(".")
    if not _DOMAIN.match(value):
        raise ValueError("must be a domain such as bank.example, without https:// or a path")
    return value


def _program(value: str) -> str:
    value = value.strip().lower()
    if not _PROGRAM.match(value):
        raise ValueError("must be a program file such as keepass.exe")
    return value


def _sorted_set(values: list[str]) -> list[str]:
    return sorted(set(values))


def _unique(values: list[uuid.UUID]) -> list[uuid.UUID]:
    return list(dict.fromkeys(values))


Domain = Annotated[str, AfterValidator(_domain)]
Programs = Annotated[
    list[Annotated[str, AfterValidator(_program)]],
    Field(max_length=200),
    AfterValidator(_sorted_set),
]
Domains = Annotated[list[Domain], Field(max_length=200), AfterValidator(_sorted_set)]


class PolicyIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    record_activity: bool = False
    record_applications: bool = False
    record_websites: bool = False
    take_screenshots: bool = False
    screenshot_seconds: ScreenshotSeconds = 120
    screenshot_keep_days: KeepDays = 30
    only_scheduled_hours: bool = True
    idle_after_minutes: Minutes = 5
    excluded_applications: Programs = []
    excluded_websites: Domains = []


class PolicyPatch(Patch):
    clearable: ClassVar[frozenset[str]] = frozenset()

    name: Name | None = None
    record_activity: bool | None = None
    record_applications: bool | None = None
    record_websites: bool | None = None
    take_screenshots: bool | None = None
    screenshot_seconds: ScreenshotSeconds | None = None
    screenshot_keep_days: KeepDays | None = None
    only_scheduled_hours: bool | None = None
    idle_after_minutes: Minutes | None = None
    excluded_applications: Programs | None = None
    excluded_websites: Domains | None = None


class Target(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str


class PolicyOut(PolicyIn):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_default: bool
    teams: list[Target]
    employees: list[Target]
    # The text that employees with this policy have to accept.
    data_collected: list[str]


class AssignIn(BaseModel):
    """The teams and employees that have this policy from now on, instead of those it had before."""

    model_config = ConfigDict(extra="forbid")

    team_ids: Annotated[list[uuid.UUID], Field(max_length=500), AfterValidator(_unique)] = []
    employee_ids: Annotated[list[uuid.UUID], Field(max_length=500), AfterValidator(_unique)] = []


class Window(BaseModel):
    start: datetime
    end: datetime


class DevicePolicy(BaseModel):
    """What this device may record. It has to show the notice before it follows a new version."""

    notice_version: str
    data_collected: list[str]
    accepted: bool
    record_activity: bool
    record_applications: bool
    record_websites: bool
    take_screenshots: bool
    screenshot_seconds: int
    screenshot_keep_days: int
    idle_after_seconds: int
    excluded_applications: list[str]
    excluded_websites: list[str]
    # Recording is allowed only inside these times.
    windows: list[Window]


class AcceptNoticeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notice_version: Annotated[str, Field(max_length=40)]


class SpanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    started_at: ComputerTime
    ended_at: ComputerTime

    @model_validator(mode="after")
    def _plausible(self) -> Self:
        if not timedelta() < self.ended_at - self.started_at <= timedelta(hours=1):
            raise ValueError("must end after it starts, and within one hour")
        return self


class ActivityIn(SpanIn):
    kind: ActivityKind


class UsageIn(SpanIn):
    kind: UsageKind
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]

    @model_validator(mode="after")
    def _only_a_domain(self) -> Self:
        if self.kind == UsageKind.WEBSITE:
            self.name = _domain(self.name)
        return self


class ActivityBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sent_at: ComputerTime
    activity: Annotated[list[ActivityIn], Field(max_length=200)] = []
    usage: Annotated[list[UsageIn], Field(max_length=200)] = []


class NowIn(BaseModel):
    """What is recorded at this moment."""

    model_config = ConfigDict(extra="forbid")

    activity: ActivityKind
    since: ComputerTime
    program: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=253)]
        | None
    ) = None
    website: Annotated[str, AfterValidator(_domain)] | None = None


class BatchOut(BaseModel):
    """``ignored`` counts spans that were already stored or that the policy does not allow."""

    stored: int
    ignored: int


class TimelineEntry(BaseModel):
    kind: str
    name: str | None
    started_at: datetime
    ended_at: datetime


class Timeline(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    timezone: str
    begins_at: datetime
    ends_at: datetime
    activity: list[TimelineEntry]
    usage: list[TimelineEntry]


class UsageTotal(BaseModel):
    name: str
    seconds: int
    employees: int
