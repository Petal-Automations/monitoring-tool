import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.auth.deps import TenantContext, resolve_tenant
from app.auth.models import User
from app.core.config import get_settings
from app.core.db import set_rls_context
from app.core.errors import ApiError
from app.organizations.permissions import Permission


@asynccontextmanager
async def acting_for(
    user_id: uuid.UUID, org_id: uuid.UUID, *needed: Permission
) -> AsyncIterator[tuple[AsyncSession, TenantContext]]:
    """Read data in a background job with the rights that a person has now, not when they asked."""
    # An engine belongs to one event loop, and each job has its own.
    engine = create_async_engine(get_settings().database_url.get_secret_value(), poolclass=NullPool)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as db:
            await set_rls_context(db, user_id=user_id)
            user = await db.get(User, user_id)
            if user is None or user.disabled_at is not None:
                raise ApiError(403, "permission_denied", "This account is disabled.")
            tenant = await resolve_tenant(db, user, org_id)
            if not tenant.permissions.issuperset(needed):
                raise ApiError(403, "permission_denied", "Your role does not allow this.")
            yield db, tenant
    finally:
        await engine.dispose()
