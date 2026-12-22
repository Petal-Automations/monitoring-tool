"""analytics and reports

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0007"
down_revision: str | None = "0006"

TABLES = ("usage_categories", "category_rules", "daily_usage", "report_jobs")
ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"
CATEGORIES = (
    "('Work-related', 'work'), ('Communication', 'work'), ('Development', 'work'), "
    "('Design', 'work'), ('Administration', 'work'), ('Entertainment', 'other'), "
    "('Restricted', 'other')"
)


def upgrade() -> None:
    op.add_column("employees", sa.Column("left_on", sa.Date(), nullable=True))
    # The last change of an inactive employee was, as a rule, that they were deactivated.
    op.execute("UPDATE employees SET left_on = updated_at::date WHERE status = 'inactive'")
    op.create_table(
        "report_jobs",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("format", sa.String(length=3), nullable=False),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=True),
        sa.Column("scope", sa.String(length=64), nullable=True),
        sa.Column("storage_key", sa.String(length=200), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("row_count", sa.Integer(), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("format IN ('csv', 'pdf')", name=op.f("ck_report_jobs_format")),
        sa.CheckConstraint(
            "status IN ('waiting', 'running', 'ready', 'failed')",
            name=op.f("ck_report_jobs_status"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_report_jobs_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_report_jobs_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_report_jobs")),
    )
    op.create_index(op.f("ix_report_jobs_expires_at"), "report_jobs", ["expires_at"], unique=False)
    op.create_index(
        op.f("ix_report_jobs_organization_id_user_id_created_at"),
        "report_jobs",
        ["organization_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "usage_categories",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("rating", sa.String(length=10), nullable=False),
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
            "rating IN ('work', 'neutral', 'other')", name=op.f("ck_usage_categories_rating")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_usage_categories_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_categories")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_usage_categories_organization_id_id")
        ),
        sa.UniqueConstraint(
            "organization_id", "name", name=op.f("uq_usage_categories_organization_id_name")
        ),
    )
    op.create_table(
        "category_rules",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=253), nullable=False),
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
            "kind IN ('application', 'website')", name=op.f("ck_category_rules_kind")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "category_id"],
            ["usage_categories.organization_id", "usage_categories.id"],
            name=op.f("fk_category_rules_organization_id_category_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_category_rules_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_category_rules")),
        sa.UniqueConstraint(
            "organization_id",
            "kind",
            "name",
            name=op.f("uq_category_rules_organization_id_kind_name"),
        ),
    )
    op.create_index(
        op.f("ix_category_rules_category_id"), "category_rules", ["category_id"], unique=False
    )
    op.create_table(
        "daily_usage",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("employee_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("name", sa.String(length=253), nullable=False),
        sa.Column("seconds", sa.Integer(), nullable=False),
        sa.Column("browsing_seconds", sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('application', 'website')", name=op.f("ck_daily_usage_kind")),
        sa.CheckConstraint(
            "seconds >= 0 AND browsing_seconds BETWEEN 0 AND seconds",
            name=op.f("ck_daily_usage_seconds"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "employee_id"],
            ["employees.organization_id", "employees.id"],
            name=op.f("fk_daily_usage_organization_id_employee_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_daily_usage_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("employee_id", "day", "kind", "name", name=op.f("pk_daily_usage")),
    )
    op.create_index(
        op.f("ix_daily_usage_organization_id_day"),
        "daily_usage",
        ["organization_id", "day"],
        unique=False,
    )

    app_role = get_settings().db_app_role
    for table in TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    op.execute(
        "INSERT INTO usage_categories (id, organization_id, name, rating) "
        "SELECT gen_random_uuid(), o.id, c.name, c.rating "
        f"FROM organizations o CROSS JOIN (VALUES {CATEGORIES}) AS c (name, rating)"
    )
    # Days that already exist get calendar days in the organization's time zone. The application
    # replaces a day with the exact working day as soon as something new arrives for it.
    op.execute(
        "INSERT INTO daily_usage "
        "(organization_id, employee_id, day, kind, name, seconds, browsing_seconds) "
        "SELECT u.organization_id, u.employee_id, (u.started_at AT TIME ZONE s.timezone)::date, "
        "u.kind, u.name, round(sum(extract(epoch FROM u.ended_at - u.started_at)))::int, 0 "
        "FROM usage_spans u JOIN organization_settings s USING (organization_id) "
        "GROUP BY 1, 2, 3, 4, 5"
    )
    op.execute(
        "UPDATE roles SET permissions = permissions || '{reports.create}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin', 'hr_manager', 'team_manager', 'supervisor')"
    )
    op.execute(
        "UPDATE roles SET permissions = permissions || '{categories.manage}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin')"
    )


def downgrade() -> None:
    op.drop_column("employees", "left_on")
    op.execute(
        "UPDATE roles SET permissions = array_remove(array_remove(permissions, 'reports.create'), "
        "'categories.manage') WHERE is_system"
    )
    op.drop_index(op.f("ix_daily_usage_organization_id_day"), table_name="daily_usage")
    op.drop_table("daily_usage")
    op.drop_index(op.f("ix_category_rules_category_id"), table_name="category_rules")
    op.drop_table("category_rules")
    op.drop_table("usage_categories")
    op.drop_index(
        op.f("ix_report_jobs_organization_id_user_id_created_at"), table_name="report_jobs"
    )
    op.drop_index(op.f("ix_report_jobs_expires_at"), table_name="report_jobs")
    op.drop_table("report_jobs")
