"""monitoring and attendance

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0004"
down_revision: str | None = "0003"

TABLES = {
    "monitoring_policies": "SELECT, INSERT, UPDATE, DELETE",
    "policy_assignments": "SELECT, INSERT, DELETE",
    # Measured data and corrections cannot be changed by the application, only added.
    "activity_spans": "SELECT, INSERT",
    "usage_spans": "SELECT, INSERT",
    "attendance_records": "SELECT, INSERT, UPDATE",
    "attendance_adjustments": "SELECT, INSERT",
    "leave_records": "SELECT, INSERT, DELETE",
}

ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"

EVERYTHING = [
    "activity.read",
    "attendance.manage",
    "attendance.read",
    "policies.manage",
    "policies.read",
]
ADDED = {
    "owner": EVERYTHING,
    "admin": EVERYTHING,
    "hr_manager": ["activity.read", "attendance.manage", "attendance.read", "policies.read"],
    "team_manager": ["activity.read", "attendance.read"],
    "supervisor": ["activity.read", "attendance.read"],
}


def _change_roles(sql: str) -> None:
    for key, permissions in ADDED.items():
        op.get_bind().execute(sa.text(sql), {"key": key, "permissions": permissions})


def upgrade() -> None:
    op.create_table(
        "monitoring_policies",
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("record_activity", sa.Boolean(), nullable=False),
        sa.Column("record_applications", sa.Boolean(), nullable=False),
        sa.Column("record_websites", sa.Boolean(), nullable=False),
        sa.Column("only_scheduled_hours", sa.Boolean(), nullable=False),
        sa.Column("idle_after_minutes", sa.Integer(), nullable=False),
        sa.Column("excluded_applications", sa.ARRAY(sa.String(length=100)), nullable=False),
        sa.Column("excluded_websites", sa.ARRAY(sa.String(length=253)), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "idle_after_minutes BETWEEN 1 AND 60",
            name=op.f("ck_monitoring_policies_idle_after_minutes"),
        ),
        sa.CheckConstraint(
            "record_activity OR NOT (record_applications OR record_websites)",
            name=op.f("ck_monitoring_policies_usage_needs_activity"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_monitoring_policies_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_monitoring_policies")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_monitoring_policies_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_monitoring_policies_organization_id_name")
        ),
    )
    op.create_index(
        op.f("ix_monitoring_policies_organization_id"),
        "monitoring_policies",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "uq_monitoring_policies_one_default",
        "monitoring_policies",
        ["organization_id"],
        unique=True,
        postgresql_where=sa.text("is_default"),
    )
    op.create_table(
        "attendance_adjustments",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("first_in", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_out", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reason", sa.String(length=300), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("last_out > first_in", name=op.f("ck_attendance_adjustments_positive")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_attendance_adjustments_created_by"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_attendance_adjustments_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_attendance_adjustments_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_attendance_adjustments")),
    )
    op.create_index(
        op.f("ix_attendance_adjustments_employee_id_day"),
        "attendance_adjustments",
        ["employee_id", "day"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attendance_adjustments_organization_id"),
        "attendance_adjustments",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "attendance_records",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("first_in", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_out", sa.DateTime(timezone=True), nullable=False),
        sa.Column("active_seconds", sa.Integer(), nullable=False),
        sa.Column("idle_seconds", sa.Integer(), nullable=False),
        sa.Column("break_seconds", sa.Integer(), nullable=False),
        sa.Column("expected_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("late_seconds", sa.Integer(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_attendance_records_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_attendance_records_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("employee_id", "day", name=op.f("pk_attendance_records")),
    )
    op.create_index(
        op.f("ix_attendance_records_organization_id"),
        "attendance_records",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_attendance_records_organization_id_day"),
        "attendance_records",
        ["organization_id", "day"],
        unique=False,
    )
    op.create_table(
        "leave_records",
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("first_day", sa.Date(), nullable=False),
        sa.Column("last_day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('paid', 'unpaid')", name=op.f("ck_leave_records_kind")),
        sa.CheckConstraint("last_day >= first_day", name=op.f("ck_leave_records_order")),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name=op.f("fk_leave_records_created_by"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_leave_records_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_leave_records_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_leave_records")),
    )
    op.create_index(
        op.f("ix_leave_records_employee_id_first_day"),
        "leave_records",
        ["employee_id", "first_day"],
        unique=False,
    )
    op.create_index(
        op.f("ix_leave_records_organization_id"), "leave_records", ["organization_id"], unique=False
    )
    op.create_table(
        "policy_assignments",
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("team_id", sa.Uuid(), nullable=True),
        sa.Column("employee_id", sa.Uuid(), nullable=True),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "num_nonnulls(team_id, employee_id) = 1", name=op.f("ck_policy_assignments_one_target")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_policy_assignments_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "policy_id"],
            ["monitoring_policies.organization_id", "monitoring_policies.id"],
            name=op.f("fk_policy_assignments_organization_id_policy_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "team_id"],
            ["teams.organization_id", "teams.id"],
            name=op.f("fk_policy_assignments_organization_id_team_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_policy_assignments_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_policy_assignments")),
        sa.UniqueConstraint("employee_id", name=op.f("uq_policy_assignments_employee_id")),
        sa.UniqueConstraint("team_id", name=op.f("uq_policy_assignments_team_id")),
    )
    op.create_index(
        op.f("ix_policy_assignments_organization_id"),
        "policy_assignments",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_policy_assignments_policy_id"), "policy_assignments", ["policy_id"], unique=False
    )
    op.create_table(
        "activity_spans",
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('active', 'idle', 'break')", name=op.f("ck_activity_spans_kind")
        ),
        sa.CheckConstraint("ended_at > started_at", name=op.f("ck_activity_spans_positive")),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_activity_spans_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_activity_spans_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_activity_spans_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id", "id", name=op.f("pk_activity_spans")),
    )
    op.create_index(
        op.f("ix_activity_spans_employee_id_started_at"),
        "activity_spans",
        ["employee_id", "started_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_activity_spans_organization_id"),
        "activity_spans",
        ["organization_id"],
        unique=False,
    )
    op.create_table(
        "usage_spans",
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=253), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.CheckConstraint("kind IN ('application', 'website')", name=op.f("ck_usage_spans_kind")),
        sa.CheckConstraint("ended_at > started_at", name=op.f("ck_usage_spans_positive")),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_usage_spans_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_usage_spans_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_usage_spans_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("device_id", "id", name=op.f("pk_usage_spans")),
    )
    op.create_index(
        op.f("ix_usage_spans_employee_id_started_at"),
        "usage_spans",
        ["employee_id", "started_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_usage_spans_organization_id"), "usage_spans", ["organization_id"], unique=False
    )
    op.add_column(
        "devices",
        sa.Column(
            "accepted_kinds", sa.ARRAY(sa.String(length=20)), nullable=False, server_default="{}"
        ),
    )
    op.alter_column(
        "devices",
        "notice_version",
        existing_type=sa.INTEGER(),
        type_=sa.String(length=40),
        existing_nullable=False,
        postgresql_using="notice_version::text",
    )
    op.alter_column("devices", "accepted_kinds", server_default=None)
    op.add_column(
        "devices",
        sa.Column("notice_waiting", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("devices", "notice_waiting", server_default=None)

    app_role = get_settings().db_app_role
    for table, privileges in TABLES.items():
        op.execute(f"GRANT {privileges} ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    # Existing organizations start like new ones: nothing about activity is recorded.
    op.execute(
        "INSERT INTO monitoring_policies (id, organization_id, name, is_default, record_activity, "
        "record_applications, record_websites, only_scheduled_hours, idle_after_minutes, "
        "excluded_applications, excluded_websites) "
        "SELECT gen_random_uuid(), id, 'Standard', true, false, false, false, true, 5, '{}', '{}' "
        "FROM organizations"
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
    op.alter_column(
        "devices",
        "notice_version",
        existing_type=sa.String(length=40),
        type_=sa.INTEGER(),
        existing_nullable=False,
        postgresql_using="1",
    )
    op.drop_column("devices", "notice_waiting")
    op.drop_column("devices", "accepted_kinds")
    op.drop_index(op.f("ix_usage_spans_organization_id"), table_name="usage_spans")
    op.drop_index(op.f("ix_usage_spans_employee_id_started_at"), table_name="usage_spans")
    op.drop_table("usage_spans")
    op.drop_index(op.f("ix_activity_spans_organization_id"), table_name="activity_spans")
    op.drop_index(op.f("ix_activity_spans_employee_id_started_at"), table_name="activity_spans")
    op.drop_table("activity_spans")
    op.drop_index(op.f("ix_policy_assignments_policy_id"), table_name="policy_assignments")
    op.drop_index(op.f("ix_policy_assignments_organization_id"), table_name="policy_assignments")
    op.drop_table("policy_assignments")
    op.drop_index(op.f("ix_leave_records_organization_id"), table_name="leave_records")
    op.drop_index(op.f("ix_leave_records_employee_id_first_day"), table_name="leave_records")
    op.drop_table("leave_records")
    op.drop_index(
        op.f("ix_attendance_records_organization_id_day"), table_name="attendance_records"
    )
    op.drop_index(op.f("ix_attendance_records_organization_id"), table_name="attendance_records")
    op.drop_table("attendance_records")
    op.drop_index(
        op.f("ix_attendance_adjustments_organization_id"), table_name="attendance_adjustments"
    )
    op.drop_index(
        op.f("ix_attendance_adjustments_employee_id_day"), table_name="attendance_adjustments"
    )
    op.drop_table("attendance_adjustments")
    op.drop_index(
        "uq_monitoring_policies_one_default",
        table_name="monitoring_policies",
        postgresql_where=sa.text("is_default"),
    )
    op.drop_index(op.f("ix_monitoring_policies_organization_id"), table_name="monitoring_policies")
    op.drop_table("monitoring_policies")
