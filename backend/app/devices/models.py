import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, CreatedAtMixin, IdMixin


class EventKind(StrEnum):
    COMPUTER_STARTED = "computer_started"
    COMPUTER_STOPPING = "computer_stopping"
    SESSION_ENDING = "session_ending"
    AGENT_STARTED = "agent_started"
    AGENT_STOPPED = "agent_stopped"
    # The previous run ended without a goodbye: a crash, a power cut or a killed process.
    AGENT_INTERRUPTED = "agent_interrupted"


class DeviceStatus(StrEnum):
    ONLINE = "online"
    OFFLINE = "offline"


def _device_fk() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["organization_id", "device_id"],
        ["devices.organization_id", "devices.id"],
        ondelete="CASCADE",
    )


class _TenantRow:
    organization_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("organizations.id", ondelete="CASCADE"), index=True
    )


class Device(_TenantRow, IdMixin, Base):
    """One Windows account on one computer, linked to one employee."""

    __tablename__ = "devices"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        ForeignKeyConstraint(
            ["organization_id", "employee_id"], ["employees.organization_id", "employees.id"]
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column(index=True)
    name: Mapped[str] = mapped_column(String(80))
    os_version: Mapped[str] = mapped_column(String(80))
    agent_version: Mapped[str] = mapped_column(String(40))
    enrolled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    # Which description of the collected data the employee accepted when linking the computer.
    notice_version: Mapped[str] = mapped_column(String(40))
    accepted_kinds: Mapped[list[str]] = mapped_column(ARRAY(String(20)), default=list)
    # The current policy has a notice that the user has not accepted yet. As of the last heartbeat.
    notice_waiting: Mapped[bool] = mapped_column(default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # The latest heartbeat. Only changes between online and offline are kept as history.
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    clock_skew_seconds: Mapped[int] = mapped_column(Integer, default=0)
    pending_events: Mapped[int] = mapped_column(Integer, default=0)
    lost_events: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(String(40))
    # The agent said goodbye, so the device is not connected although it was seen a moment ago.
    stopped: Mapped[bool] = mapped_column(default=False)
    # What is recorded at this moment, for the live page. It is replaced and never kept as history.
    doing: Mapped[str | None] = mapped_column(String(10))
    doing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    program: Mapped[str | None] = mapped_column(String(253))
    website: Mapped[str | None] = mapped_column(String(253))


class DeviceCredential(_TenantRow, IdMixin, CreatedAtMixin, Base):
    """A secret of one device. A replacement ends the old one when it is first used."""

    __tablename__ = "device_credentials"
    __table_args__ = (_device_fk(),)

    device_id: Mapped[uuid.UUID] = mapped_column(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    first_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceEnrollment(_TenantRow, IdMixin, CreatedAtMixin, Base):
    """Permission for one computer to link itself to one employee."""

    __tablename__ = "device_enrollments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            ondelete="CASCADE",
        ),
        Index(
            "uq_device_enrollments_one_open",
            "employee_id",
            unique=True,
            postgresql_where=text("used_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    employee_id: Mapped[uuid.UUID] = mapped_column()
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceEvent(_TenantRow, Base):
    __tablename__ = "device_events"
    __table_args__ = (
        _device_fk(),
        CheckConstraint(
            "kind IN ({})".format(", ".join(f"'{kind}'" for kind in EventKind)), name="kind"
        ),
        Index(None, "device_id", "occurred_at"),
    )

    # The agent chooses the ID, so an event that is sent twice is stored once.
    device_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class DeviceStatusChange(_TenantRow, IdMixin, Base):
    __tablename__ = "device_status_history"
    __table_args__ = (
        _device_fk(),
        CheckConstraint("status IN ('online', 'offline')", name="status"),
        Index(None, "device_id", "at"),
    )

    device_id: Mapped[uuid.UUID] = mapped_column()
    status: Mapped[str] = mapped_column(String(10))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
