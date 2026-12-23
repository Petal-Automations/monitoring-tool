import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints

from app.core.moment import ComputerTime
from app.devices.models import DeviceStatus, EventKind
from app.monitoring.schemas import NowIn

Token = Annotated[str, Field(min_length=40, max_length=200)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Version = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+[0-9A-Za-z.+-]{0,28}$")]
Count = Annotated[int, Field(ge=0, le=2_000_000_000)]
# A code and never free text, so that an agent cannot leak file names or window titles here.
ErrorCode = Annotated[str, StringConstraints(pattern=r"^[a-z_]{1,40}$")]

Issue = Literal["clock_wrong", "events_waiting", "events_lost", "agent_error", "notice_waiting"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EnrollmentIn(Strict):
    employee_id: uuid.UUID


class EnrollmentOut(BaseModel):
    """``link`` is shown once. It holds the server address and a secret that works once."""

    link: str
    expires_at: datetime
    # What the employee will have to agree to, for the person who sets up the computer.
    data_collected: list[str]
    records_activity: bool
    only_scheduled_hours: bool


class EnrollmentTokenIn(Strict):
    token: Token


class EnrollmentPreview(BaseModel):
    organization_name: str
    employee_name: str
    privacy_contact_email: str | None
    notice_version: str
    data_collected: list[str]


class EnrollIn(EnrollmentTokenIn):
    # Must be the version that the agent showed, so that nobody accepts something unseen.
    accepted_notice_version: Annotated[str, Field(max_length=40)]
    name: Label
    os_version: Label
    agent_version: Version


class EnrollOut(BaseModel):
    device_id: uuid.UUID
    credential: str
    heartbeat_seconds: int


class HeartbeatIn(Strict):
    # Any time, because this is how managers learn about a wrong clock.
    sent_at: AwareDatetime
    os_version: Label
    agent_version: Version
    pending_events: Count = 0
    lost_events: Count = 0
    last_error: ErrorCode | None = None
    now: NowIn | None = None


class HeartbeatOut(BaseModel):
    server_time: datetime
    heartbeat_seconds: int
    rotate_credential: bool
    # Working hours and holidays change too, so the agent asks for its policy when this differs.
    policy_version: str


class CredentialOut(BaseModel):
    credential: str


class EventIn(Strict):
    id: uuid.UUID
    kind: EventKind
    occurred_at: ComputerTime


class EventsIn(Strict):
    sent_at: ComputerTime
    events: list[EventIn] = Field(min_length=1, max_length=200)


class EventsOut(BaseModel):
    stored: int
    duplicates: int


class DeviceOut(BaseModel):
    id: uuid.UUID
    name: str
    employee_id: uuid.UUID
    employee_name: str
    os_version: str
    agent_version: str
    status: Literal["online", "offline", "revoked"]
    issues: list[Issue]
    last_seen_at: datetime
    enrolled_at: datetime
    revoked_at: datetime | None


class DeviceEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: EventKind
    occurred_at: datetime


class DeviceStatusChangeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: DeviceStatus
    at: datetime


class DeviceDetail(DeviceOut):
    """The device with its most recent events and connection changes, newest first."""

    events: list[DeviceEventOut]
    status_changes: list[DeviceStatusChangeOut]


class OwnDevice(BaseModel):
    name: str
    status: Literal["online", "offline"]
    last_seen_at: datetime
    enrolled_at: datetime
    agent_version: str
