"""Turn database constraint failures into API errors.

Unique and foreign-key constraints decide, not a query beforehand, so parallel requests cannot slip
through. Foreign keys include the organization, so an ID from another tenant fails like an unknown
one.
"""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Base
from app.core.errors import ApiError

_FOREIGN_KEY = "23503"
_UNIQUE = "23505"


async def flush_or_reject(db: AsyncSession, duplicate: str) -> None:
    try:
        await db.flush()
    except IntegrityError as exc:
        state = getattr(exc.orig, "sqlstate", None)
        if state == _UNIQUE:
            raise ApiError(409, "already_exists", duplicate) from exc
        if state == _FOREIGN_KEY:
            raise ApiError(422, "unknown_reference", "A selected item does not exist.") from exc
        raise


async def delete_or_reject(db: AsyncSession, row: Base, in_use: str) -> None:
    await db.delete(row)
    try:
        await db.flush()
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) == _FOREIGN_KEY:
            raise ApiError(409, "in_use", in_use) from exc
        raise
