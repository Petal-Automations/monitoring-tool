import uuid
from datetime import date, datetime

from pydantic import BaseModel

from app.attendance.schemas import AttendanceDay
from app.devices.schemas import OwnDevice
from app.monitoring.schemas import TimelineEntry
from app.screenshots.schemas import ScreenshotOut, ViewOut


class ExportedView(ViewOut):
    screenshot_id: uuid.UUID


class OwnDataExport(BaseModel):
    """What was recorded about one person from ``first_day`` to ``last_day``, in ``timezone``."""

    exported_at: datetime
    full_name: str
    work_email: str | None
    employee_code: str | None
    first_day: date
    last_day: date
    timezone: str
    devices: list[OwnDevice]
    attendance: list[AttendanceDay]
    activity: list[TimelineEntry]
    usage: list[TimelineEntry]
    screenshots: list[ScreenshotOut]
    # Everybody who opened one of the pictures in this time, also of older or deleted pictures.
    screenshot_views: list[ExportedView]
