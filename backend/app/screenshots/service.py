import io
import uuid
import warnings
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta

from anyio.to_thread import run_sync
from PIL import Image
from sqlalchemy import ColumnElement
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.entitlements import storage_query
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.storage import StorageError, get_storage, is_configured, unavailable
from app.screenshots.models import Screenshot, ScreenshotStatus, ScreenshotView
from app.screenshots.schemas import (
    MAX_BYTES,
    OpenedOut,
    OpenOut,
    ScreenshotOut,
)

log = get_logger(__name__)

CONTENT_TYPE = "image/jpeg"
UPLOAD_SECONDS = 300
VIEW_SECONDS = 60
# An upload that was never confirmed is deleted after this.
KEEP_WAITING = timedelta(days=1)


async def in_storage[T](action: Callable[[], T]) -> T:
    """Run a storage call in a thread. A failure answers 503, so that the caller tries again."""
    if not is_configured():
        raise unavailable()
    try:
        return await run_sync(action)
    except StorageError as error:
        log.error("storage_failed", error=type(error).__name__)
        raise unavailable() from error


async def storage_is_full(db: AsyncSession, org_id: uuid.UUID, limit: int | None) -> bool:
    """Counted every five minutes at most, because each computer asks for each picture."""
    if limit is None:
        return False
    key = f"storage-used:{org_id}"
    known = await get_redis().get(key)
    if known is None:
        known = await db.scalar(storage_query(org_id))
        await get_redis().set(key, int(known), ex=300)
    return int(known) >= limit


def is_intact(content: bytes, screenshot: Screenshot) -> bool:
    """Whether this is the JPEG that the device described. It is decoded completely."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(content), formats=["JPEG"]) as image:
                if image.size != (screenshot.width, screenshot.height):
                    return False
                image.load()
    except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        return False
    return True


async def confirm(screenshot: Screenshot) -> bool | None:
    """Check an uploaded image. None means that nothing arrived."""
    key = screenshot.storage_key
    content = await in_storage(lambda: get_storage().read(key, limit=MAX_BYTES))
    if content is None:
        return None
    if await run_sync(is_intact, content, screenshot):
        screenshot.status = ScreenshotStatus.STORED
        return True
    await in_storage(lambda: get_storage().delete([key]))
    return False


def visible(now: datetime) -> ColumnElement[bool]:
    """Images that people may see. An expired one is gone for them before the cleanup runs."""
    return (Screenshot.status == ScreenshotStatus.STORED) & (Screenshot.expires_at > now)


def out(screenshot: Screenshot, employee_name: str, device_name: str) -> ScreenshotOut:
    return ScreenshotOut(
        id=screenshot.id,
        employee_id=screenshot.employee_id,
        employee_name=employee_name,
        device_name=device_name,
        taken_at=screenshot.taken_at,
        program=screenshot.program,
        size_bytes=screenshot.size_bytes,
        width=screenshot.width,
        height=screenshot.height,
        expires_at=screenshot.expires_at,
    )


async def open_images(
    db: AsyncSession, found: Sequence[Screenshot], viewer_id: uuid.UUID
) -> OpenOut:
    """Sign short-lived addresses, and record each one as a view before the caller gets it."""
    if not is_configured():
        raise unavailable()
    db.add_all(
        ScreenshotView(
            organization_id=s.organization_id,
            screenshot_id=s.id,
            employee_id=s.employee_id,
            user_id=viewer_id,
            taken_at=s.taken_at,
        )
        for s in found
    )
    storage = get_storage()
    return OpenOut(
        expires_in_seconds=VIEW_SECONDS,
        images=[
            OpenedOut(id=s.id, url=storage.sign_download(s.storage_key, seconds=VIEW_SECONDS))
            for s in found
        ],
    )


def expiry(taken_at: datetime, days: int) -> datetime:
    return taken_at + timedelta(days=days)


def key_for(org_id: uuid.UUID, employee_id: uuid.UUID, taken_at: datetime) -> str:
    # A random name, so that knowing an ID never helps to guess a key.
    day = taken_at.astimezone(UTC)
    return f"{org_id}/screenshots/{employee_id}/{day:%Y/%m/%d}/{uuid.uuid4().hex}.jpg"
