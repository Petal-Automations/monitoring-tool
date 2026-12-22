import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.notifications.kinds import Kind


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: Kind
    title: str
    text: str
    # The page in the application that shows more.
    path: str
    created_at: datetime
    read_at: datetime | None


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class ReadIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Without a list, all of them.
    ids: Annotated[list[uuid.UUID], Field(max_length=100)] | None = None


class NotificationSettingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Kind
    in_app: bool
    email: bool


class NotificationSettingOut(NotificationSettingIn):
    model_config = ConfigDict(from_attributes=True)
