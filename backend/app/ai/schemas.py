import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.ai.facts import Measure
from app.core.schemas import Patch
from app.reports.schemas import Filters

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]


# What the model returns. Every field has to be there, and nothing else can be.


class Role(StrEnum):
    FINDING = "finding"
    UNCERTAIN = "uncertain"
    SUGGESTION = "suggestion"


class Written(BaseModel):
    role: Role
    text: str
    facts: list[str]


class Text(BaseModel):
    statements: list[Written]


class WhyNot(StrEnum):
    NOT_RECORDED = "not_recorded"
    UNKNOWN_NAME = "unknown_name"
    PERSONNEL_DECISION = "personnel_decision"
    UNCLEAR = "unclear"


class Group(StrEnum):
    NONE = "none"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    EMPLOYEE = "employee"
    TEAM = "team"
    DEPARTMENT = "department"
    CATEGORY = "category"
    APPLICATION = "application"
    WEBSITE = "website"


class Plan(BaseModel):
    """Which numbers answer a question. The server decides whether they may be read."""

    why_not: WhyNot | None
    first_day: date
    last_day: date
    compare_first_day: date | None
    compare_last_day: date | None
    group_by: Group
    measures: list[Measure]
    order: Literal["highest", "lowest", "name"]
    limit: int
    team: str | None
    department: str | None
    employee: str | None


# What the API takes and returns.


class AiSettingsOut(BaseModel):
    # The provider that this server uses, or null if none is set up.
    provider: str | None
    provider_name: str | None
    model: str | None
    enabled: bool
    share_usage_names: bool
    tokens_this_month: int
    tokens_per_month: int


class AiSettingsPatch(Patch):
    enabled: bool | None = None
    share_usage_names: bool | None = None


class InsightIn(BaseModel):
    """A question, or the days and people for a summary."""

    model_config = ConfigDict(extra="forbid")

    question: Question | None = None
    summary: Filters | None = None

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if (self.question is None) == (self.summary is None):
            raise ValueError("send either a question or the days of a summary")
        return self


class FactOut(BaseModel):
    id: str
    label: str
    value: str


class StatementOut(BaseModel):
    role: Role
    text: str
    facts: list[str]


class Result(BaseModel):
    # The days and people that the numbers are about, as the server understood them.
    about: str
    statements: list[StatementOut]
    facts: list[FactOut]
    # Limits of the data, such as "usage_names_hidden".
    notes: list[str]
    # Statements that were left out because their numbers were not in the facts.
    removed: int
    why_not: WhyNot | None = None


class InsightOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    kind: Literal["summary", "question"]
    question: str | None
    filters: Filters | None
    status: Literal["waiting", "running", "ready", "failed"]
    # Why it failed, such as "provider_busy".
    error: str | None
    model: str | None
    created_at: datetime
    finished_at: datetime | None
    expires_at: datetime


class InsightDetail(InsightOut):
    result: Result | None
