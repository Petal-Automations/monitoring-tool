import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.moment import ComputerTime
from app.core.pagination import Page

MAX_BYTES = 3_000_000
MAX_SIDE = 10_000


class ScreenshotIn(BaseModel):
    """The description of an image that a device wants to upload."""

    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    sent_at: ComputerTime
    taken_at: ComputerTime
    program: Annotated[str, StringConstraints(min_length=1, max_length=253)] | None = None
    sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    size_bytes: Annotated[int, Field(ge=100, le=MAX_BYTES)]
    width: Annotated[int, Field(ge=1, le=MAX_SIDE)]
    height: Annotated[int, Field(ge=1, le=MAX_SIDE)]


class UploadOut(BaseModel):
    """``upload``: send the image to ``url`` with ``headers``, then confirm it.

    ``stored``: it is already here. ``discard``: the policy does not allow it, so delete it.
    """

    status: Literal["upload", "stored", "discard"]
    url: str | None = None
    headers: dict[str, str] = {}


class StoredOut(BaseModel):
    """``upload`` means that no image arrived, so the device has to ask for an address again."""

    status: Literal["stored", "upload", "discard"]


class ScreenshotOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_name: str
    device_name: str
    taken_at: datetime
    program: str | None
    size_bytes: int
    width: int
    height: int
    expires_at: datetime


class ScreenshotPage(Page[ScreenshotOut]):
    # Days begin and end in this time zone.
    timezone: str


class ViewOut(BaseModel):
    viewer_name: str | None
    viewed_at: datetime


class ScreenshotDetail(ScreenshotOut):
    views: list[ViewOut]


class OpenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=50)]


class OpenedOut(BaseModel):
    id: uuid.UUID
    url: str


class OpenOut(BaseModel):
    """Addresses that work for a short time. Each one is in the access log now."""

    expires_in_seconds: int
    images: list[OpenedOut]
