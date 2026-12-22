"""ai insights

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0008"
down_revision: str | None = "0007"

TABLES = ("ai_settings", "ai_usage", "ai_insights")
ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"


def upgrade() -> None:
    op.create_table(
        "ai_insights",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=10), nullable=False),
        sa.Column("question", sa.String(length=500), nullable=True),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("error", sa.String(length=40), nullable=True),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("scope", sa.String(length=64), nullable=True),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(kind = 'question') = (question IS NOT NULL) AND kind IN ('summary', 'question')",
            name=op.f("ck_ai_insights_kind"),
        ),
        sa.CheckConstraint(
            "status IN ('waiting', 'running', 'ready', 'failed')",
            name=op.f("ck_ai_insights_status"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_ai_insights_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_ai_insights_user_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_insights")),
    )
    op.create_index(op.f("ix_ai_insights_expires_at"), "ai_insights", ["expires_at"], unique=False)
    op.create_index(
        op.f("ix_ai_insights_organization_id_user_id_created_at"),
        "ai_insights",
        ["organization_id", "user_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "ai_settings",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("allowed_provider", sa.String(length=40), nullable=True),
        sa.Column("share_usage_names", sa.Boolean(), nullable=False),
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
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_ai_settings_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("organization_id", name=op.f("pk_ai_settings")),
    )
    op.create_table(
        "ai_usage",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("input_tokens", sa.BigInteger(), nullable=False),
        sa.Column("output_tokens", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "input_tokens >= 0 AND output_tokens >= 0", name=op.f("ck_ai_usage_tokens")
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_ai_usage_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("organization_id", "month", name=op.f("pk_ai_usage")),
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
        "UPDATE roles SET permissions = permissions || '{ai.use}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin', 'hr_manager', 'team_manager', 'supervisor')"
    )
    op.execute(
        "UPDATE roles SET permissions = permissions || '{ai.manage}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE roles SET permissions = array_remove(array_remove(permissions, 'ai.use'), "
        "'ai.manage') WHERE is_system"
    )
    op.drop_table("ai_usage")
    op.drop_table("ai_settings")
    op.drop_index(
        op.f("ix_ai_insights_organization_id_user_id_created_at"), table_name="ai_insights"
    )
    op.drop_index(op.f("ix_ai_insights_expires_at"), table_name="ai_insights")
    op.drop_table("ai_insights")
