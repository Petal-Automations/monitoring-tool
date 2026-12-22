"""devices

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0003"
down_revision: str | None = "0002"

TABLES = {
    "devices": "SELECT, INSERT, UPDATE",
    "device_credentials": "SELECT, INSERT, UPDATE",
    "device_enrollments": "SELECT, INSERT, UPDATE",
    # What a device reported cannot be changed afterwards.
    "device_events": "SELECT, INSERT",
    "device_status_history": "SELECT, INSERT",
}

ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"

EVERYTHING = ["devices.manage", "devices.read"]
ADDED = {
    "owner": EVERYTHING,
    "admin": EVERYTHING,
    "hr_manager": EVERYTHING,
    "team_manager": ["devices.read"],
    "supervisor": ["devices.read"],
}


def _change_roles(sql: str) -> None:
    for key, permissions in ADDED.items():
        op.get_bind().execute(sa.text(sql), {"key": key, "permissions": permissions})


def upgrade() -> None:
    op.create_table(
        "device_enrollments",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_device_enrollments_created_by"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_device_enrollments_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_device_enrollments_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_enrollments")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_device_enrollments_token_hash")),
    )
    op.create_index(
        op.f("ix_device_enrollments_organization_id"),
        "device_enrollments",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "uq_device_enrollments_one_open",
        "device_enrollments",
        ["employee_id"],
        unique=True,
        postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL"),
    )
    op.create_table(
        "devices",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("os_version", sa.String(length=80), nullable=False),
        sa.Column("agent_version", sa.String(length=40), nullable=False),
        sa.Column(
            "enrolled_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("notice_version", sa.Integer(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("clock_skew_seconds", sa.Integer(), nullable=False),
        sa.Column("pending_events", sa.Integer(), nullable=False),
        sa.Column("lost_events", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(length=40), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_devices_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_devices_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_devices")),
        sa.UniqueConstraint("organization_id", "id", name=op.f("uq_devices_organization_id_id")),
    )
    op.create_index(op.f("ix_devices_employee_id"), "devices", ["employee_id"], unique=False)
    op.create_index(
        op.f("ix_devices_organization_id"), "devices", ["organization_id"], unique=False
    )
    op.create_table(
        "device_credentials",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("first_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_device_credentials_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_device_credentials_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_credentials")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_device_credentials_token_hash")),
    )
    op.create_index(
        op.f("ix_device_credentials_device_id"), "device_credentials", ["device_id"], unique=False
    )
    op.create_index(
        op.f("ix_device_credentials_organization_id"),
        "device_credentials",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "device_events",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('computer_started', 'computer_stopping', 'session_ending', "
            "'agent_started', 'agent_stopped', 'agent_interrupted')",
            name=op.f("ck_device_events_kind"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_device_events_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_device_events_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id", "id", name=op.f("pk_device_events")),
    )
    op.create_index(
        op.f("ix_device_events_device_id_occurred_at"),
        "device_events",
        ["device_id", "occurred_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_device_events_organization_id"), "device_events", ["organization_id"], unique=False
    )
    op.create_table(
        "device_status_history",
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "status IN ('online', 'offline')", name=op.f("ck_device_status_history_status")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_device_status_history_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_device_status_history_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_device_status_history")),
    )
    op.create_index(
        op.f("ix_device_status_history_device_id_at"),
        "device_status_history",
        ["device_id", "at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_device_status_history_organization_id"),
        "device_status_history",
        ["organization_id"],
        unique=False,
    )

    app_role = get_settings().db_app_role
    for table, privileges in TABLES.items():
        op.execute(f"GRANT {privileges} ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    _change_roles(
        "UPDATE roles SET permissions = permissions || CAST(:permissions AS varchar[]) "
        "WHERE is_system AND key = :key"
    )


def downgrade() -> None:
    _change_roles(
        "UPDATE roles SET permissions = ARRAY(SELECT p FROM unnest(permissions) p "
        "WHERE p <> ALL(CAST(:permissions AS varchar[]))) WHERE is_system AND key = :key"
    )
    op.drop_index(
        op.f("ix_device_status_history_organization_id"), table_name="device_status_history"
    )
    op.drop_index(op.f("ix_device_status_history_device_id_at"), table_name="device_status_history")
    op.drop_table("device_status_history")
    op.drop_index(op.f("ix_device_events_organization_id"), table_name="device_events")
    op.drop_index(op.f("ix_device_events_device_id_occurred_at"), table_name="device_events")
    op.drop_table("device_events")
    op.drop_index(op.f("ix_device_credentials_organization_id"), table_name="device_credentials")
    op.drop_index(op.f("ix_device_credentials_device_id"), table_name="device_credentials")
    op.drop_table("device_credentials")
    op.drop_index(op.f("ix_devices_organization_id"), table_name="devices")
    op.drop_index(op.f("ix_devices_employee_id"), table_name="devices")
    op.drop_table("devices")
    op.drop_index(
        "uq_device_enrollments_one_open",
        table_name="device_enrollments",
        postgresql_where=sa.text("used_at IS NULL AND revoked_at IS NULL"),
    )
    op.drop_index(op.f("ix_device_enrollments_organization_id"), table_name="device_enrollments")
    op.drop_table("device_enrollments")
