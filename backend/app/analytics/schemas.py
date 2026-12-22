import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.analytics.models import Rating
from app.core.schemas import Patch
from app.monitoring.models import UsageKind

CategoryName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class MetricsOut(BaseModel):
    """Totals over people and days. ``*_days`` count one for each person and day."""

    model_config = ConfigDict(from_attributes=True)

    present_days: int
    absent_days: int
    leave_days: int
    late_days: int
    attendance_seconds: int
    active_seconds: int
    idle_seconds: int
    break_seconds: int
    # Active and idle time together, or attendance without breaks on corrected days.
    worked_seconds: int
    planned_seconds: int
    overtime_seconds: int


class Period(BaseModel):
    """A day, or the part of a week or month that lies in the range."""

    first_day: date
    last_day: date
    metrics: MetricsOut


class AttendanceAnalytics(BaseModel):
    first_day: date
    last_day: date
    people: int
    total: MetricsOut
    # The same number of days right before, for a comparison.
    previous: MetricsOut
    periods: list[Period]


class GroupMetrics(BaseModel):
    """One employee, team or department. Without an ID, the people who have none."""

    id: uuid.UUID | None
    name: str | None
    people: int
    metrics: MetricsOut


class CategoryTotal(BaseModel):
    """Active time in one category. Without an ID, what is in no category."""

    category_id: uuid.UUID | None
    name: str | None
    rating: Rating | None
    seconds: int


class UsageRow(BaseModel):
    name: str
    seconds: int
    employees: int
    category_id: uuid.UUID | None


class UsageAnalytics(BaseModel):
    kind: UsageKind
    # Everything, also what is not in ``rows``, which holds the 200 with the most time.
    seconds: int
    count: int
    rows: list[UsageRow]


class CategoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: CategoryName
    rating: Rating


class CategoryPatch(Patch):
    name: CategoryName | None = None
    rating: Rating | None = None


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    rating: Rating


class RuleIn(BaseModel):
    """Without a category, the rule is removed."""

    model_config = ConfigDict(extra="forbid")

    kind: UsageKind
    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=253),
        AfterValidator(str.lower),
    ]
    category_id: uuid.UUID | None


class RuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: UsageKind
    name: str
    category_id: uuid.UUID


GroupBy = Literal["employee", "team", "department"]
Interval = Literal["day", "week", "month"]
