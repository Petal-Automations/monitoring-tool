"""How far back the recorded data of an organization goes."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.organizations.models import OrganizationSettings

# Working days begin at other times than UTC days, and a night shift lasts into the next one.
MARGIN = timedelta(days=2)


async def kept_since(db: AsyncSession, org_id: uuid.UUID, now: datetime) -> datetime:
    """Records from before this moment are not accepted any more."""
    settings = await db.get_one(OrganizationSettings, org_id)
    if settings.activity_keep_days is None:
        return datetime.min.replace(tzinfo=UTC)
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return today - timedelta(days=settings.activity_keep_days) + MARGIN
