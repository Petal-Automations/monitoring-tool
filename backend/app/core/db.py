"""Database engines, sessions and the row-level security context.

Tenant tables carry row-level security policies that read two transaction-local settings:
``app.current_org_id`` and ``app.current_user_id``. When neither is set, no tenant row is visible.
"""

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache

from sqlalchemy import DateTime, MetaData, create_engine, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_N_name)s",
            "pk": "pk_%(table_name)s",
        }
    )


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class CreatedAtMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TimestampMixin(CreatedAtMixin):
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


@lru_cache
def get_engine() -> AsyncEngine:
    s = get_settings()
    return create_async_engine(
        s.database_url.get_secret_value(),
        pool_size=s.database_pool_size,
        max_overflow=s.database_max_overflow,
        pool_pre_ping=True,
        pool_timeout=10,
        # A failed statement is logged, and its values can be personal data.
        hide_parameters=True,
    )


@lru_cache
def _session_factory() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db() -> AsyncIterator[AsyncSession]:
    """Yield a session for one request.

    Depend on this with ``scope="function"`` (see ``DbSession``) so that the commit happens before
    the response is sent. Otherwise a failed commit would reach the client as a success.
    """
    async with _session_factory()() as session:
        try:
            yield session
            await session.commit()
        except BaseException:
            await session.rollback()
            raise


@lru_cache
def _sync_session_factory() -> sessionmaker[Session]:
    s = get_settings()
    engine = create_engine(
        s.database_url.get_secret_value(), pool_size=2, pool_pre_ping=True, hide_parameters=True
    )
    return sessionmaker(engine, expire_on_commit=False)


@contextmanager
def worker_session(org_id: uuid.UUID | None = None) -> Iterator[Session]:
    """Transactional session for a background job, limited to one tenant when ``org_id`` is set."""
    with _sync_session_factory().begin() as session:
        if org_id is not None:
            session.execute(
                text("SELECT set_config('app.current_org_id', :v, true)"), {"v": str(org_id)}
            )
        yield session


async def set_rls_context(
    db: AsyncSession, *, user_id: uuid.UUID | None = None, org_id: uuid.UUID | None = None
) -> None:
    """Set the row-level security context for the current transaction only."""
    if user_id is not None:
        await db.execute(
            text("SELECT set_config('app.current_user_id', :v, true)"), {"v": str(user_id)}
        )
    if org_id is not None:
        await db.execute(
            text("SELECT set_config('app.current_org_id', :v, true)"), {"v": str(org_id)}
        )


async def assert_unprivileged_role() -> None:
    """Refuse to serve traffic with a role that bypasses row-level security."""
    async with get_engine().connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT r.rolsuper, r.rolbypassrls, EXISTS ("
                    "  SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
                    "  WHERE n.nspname = 'public' AND c.relrowsecurity"
                    "    AND pg_has_role(current_user, c.relowner, 'MEMBER')"
                    ") AS owns_tables FROM pg_roles r WHERE r.rolname = current_user"
                )
            )
        ).one()
    if any(row):
        raise RuntimeError(
            "WP_DATABASE_URL uses a role that bypasses row-level security. "
            "Connect as the unprivileged application role."
        )
