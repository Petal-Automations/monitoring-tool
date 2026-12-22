import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

# ``connected``: the agent runs, and records no activity now. That can have an ordinary
# reason, such as the end of the working hours.
State = Literal["active", "idle", "break", "connected", "offline"]


class LivePerson(BaseModel):
    employee_id: uuid.UUID
    employee_name: str
    team_name: str | None
    department_name: str | None
    state: State
    # Since when the state lasts. For ``offline`` the last contact, or null without any computer.
    since: datetime | None
    program: str | None
    website: str | None
    device_name: str | None
    last_seen_at: datetime | None
    # Attendance on the working day that runs now. Null without the permission to see attendance.
    first_in: datetime | None = None
    attendance_seconds: int | None = None


class LiveCounts(BaseModel):
    active: int = 0
    idle: int = 0
    on_break: int = 0
    connected: int = 0
    offline: int = 0


class LiveOut(BaseModel):
    """People in one state, or all. ``counts`` always covers every state."""

    at: datetime
    counts: LiveCounts
    items: list[LivePerson]
    total: int
    page: int
    page_size: int


class Hello(BaseModel):
    """The first message on the connection. Browsers cannot send headers there."""

    model_config = ConfigDict(extra="forbid")

    token: str
    organization_id: uuid.UUID
