"""screenshots

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0005"
down_revision: str | None = "0004"

TABLES = {
    "screenshots": "SELECT, INSERT, UPDATE, DELETE",
    # An access log, so the application can only add to it.
    "screenshot_views": "SELECT, INSERT",
}

ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"

CHECKS = {
    "ck_monitoring_policies_screenshot_seconds": "screenshot_seconds BETWEEN 60 AND 3600",
    "ck_monitoring_policies_screenshot_keep_days": "screenshot_keep_days BETWEEN 1 AND 365",
    "ck_monitoring_policies_usage_needs_activity": (
        "record_activity OR NOT (record_applications OR record_websites OR take_screenshots)"
    ),
}


def upgrade() -> None:
    op.create_table(
        "screenshot_views",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("screenshot_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "viewed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_screenshot_views_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_screenshot_views_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_screenshot_views_user_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screenshot_views")),
    )
    op.create_index(
        op.f("ix_screenshot_views_organization_id_viewed_at"),
        "screenshot_views",
        ["organization_id", "viewed_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_screenshot_views_screenshot_id_viewed_at"),
        "screenshot_views",
        ["screenshot_id", "viewed_at"],
        unique=False,
    )
    op.create_table(
        "screenshots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("device_id", sa.Uuid(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("policy_id", sa.Uuid(), nullable=False),
        sa.Column("taken_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("program", sa.String(length=253), nullable=True),
        sa.Column("storage_key", sa.String(length=200), nullable=False),
        sa.Column("sha256", sa.LargeBinary(length=32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('waiting', 'stored')", name=op.f("ck_screenshots_status")),
        sa.CheckConstraint(
            "size_bytes > 0 AND width > 0 AND height > 0", name=op.f("ck_screenshots_positive")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "device_id"],
            ["devices.organization_id", "devices.id"],
            name=op.f("fk_screenshots_organization_id_device_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_screenshots_organization_id_employee_id"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_screenshots_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_screenshots")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_screenshots_organization_id_id")
        ),
        sa.UniqueConstraint("storage_key", name=op.f("uq_screenshots_storage_key")),
    )
    op.create_index(
        op.f("ix_screenshots_employee_id_taken_at"),
        "screenshots",
        ["employee_id", "taken_at"],
        unique=False,
    )
    op.create_index(op.f("ix_screenshots_expires_at"), "screenshots", ["expires_at"], unique=False)
    op.create_index(
        op.f("ix_screenshots_organization_id"), "screenshots", ["organization_id"], unique=False
    )
    op.create_index(op.f("ix_screenshots_policy_id"), "screenshots", ["policy_id"], unique=False)
    op.add_column(
        "monitoring_policies",
        sa.Column("take_screenshots", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "monitoring_policies",
        sa.Column("screenshot_seconds", sa.Integer(), nullable=False, server_default="120"),
    )
    op.add_column(
        "monitoring_policies",
        sa.Column("screenshot_keep_days", sa.Integer(), nullable=False, server_default="30"),
    )

    for column in ("take_screenshots", "screenshot_seconds", "screenshot_keep_days"):
        op.alter_column("monitoring_policies", column, server_default=None)
    op.drop_constraint("ck_monitoring_policies_usage_needs_activity", "monitoring_policies")
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(name), "monitoring_policies", condition)

    app_role = get_settings().db_app_role
    for table, privileges in TABLES.items():
        op.execute(f"GRANT {privileges} ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    # Background jobs work through the organizations one by one, each inside its own context. This
    # function gives them the IDs, and nothing else, past row-level security.
    op.execute(
        "CREATE FUNCTION organization_ids() RETURNS SETOF uuid LANGUAGE sql STABLE "
        "SECURITY DEFINER SET search_path = pg_catalog, pg_temp "
        "AS 'SELECT id FROM public.organizations ORDER BY id'"
    )
    op.execute("REVOKE ALL ON FUNCTION organization_ids() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION organization_ids() TO {app_role}")
    op.execute(
        "UPDATE roles SET permissions = permissions || "
        "'{screenshots.delete,screenshots.read}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE roles SET permissions = array_remove(array_remove(permissions, "
        "'screenshots.read'), 'screenshots.delete') WHERE is_system"
    )
    op.execute("DROP FUNCTION organization_ids()")
    for name in CHECKS:
        op.drop_constraint(name, "monitoring_policies")
    op.create_check_constraint(
        op.f("ck_monitoring_policies_usage_needs_activity"),
        "monitoring_policies",
        "record_activity OR NOT (record_applications OR record_websites)",
    )
    op.drop_column("monitoring_policies", "screenshot_keep_days")
    op.drop_column("monitoring_policies", "screenshot_seconds")
    op.drop_column("monitoring_policies", "take_screenshots")
    op.drop_index(op.f("ix_screenshots_policy_id"), table_name="screenshots")
    op.drop_index(op.f("ix_screenshots_organization_id"), table_name="screenshots")
    op.drop_index(op.f("ix_screenshots_expires_at"), table_name="screenshots")
    op.drop_index(op.f("ix_screenshots_employee_id_taken_at"), table_name="screenshots")
    op.drop_table("screenshots")
    op.drop_index(
        op.f("ix_screenshot_views_screenshot_id_viewed_at"), table_name="screenshot_views"
    )
    op.drop_index(
        op.f("ix_screenshot_views_organization_id_viewed_at"), table_name="screenshot_views"
    )
    op.drop_table("screenshot_views")
