"""billing

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.core.config import get_settings

revision: str = "0009"
down_revision: str | None = "0008"

TENANT_TABLES = ("subscriptions", "invoices", "usage_records")
ORG = "(SELECT NULLIF(current_setting('app.current_org_id', true), '')::uuid)"

# Examples for a first offer. A later change is data and needs no new version of the software.
# Prices are in paise, for one employee and one period. A year costs as much as ten months.
PLANS = (
    (
        "basic",
        "Basic",
        "Attendance, active time, programs, websites and the live page.",
        [],
        100,
        0,
        14900,
    ),
    (
        "professional",
        "Professional",
        "Basic, with screenshots and with reports as PDF and CSV.",
        ["reports", "screenshots"],
        2000,
        0,
        29900,
    ),
    (
        "business",
        "Business",
        "Professional, with AI summaries and more storage.",
        ["reports", "screenshots", "ai"],
        5000,
        50_000,
        44900,
    ),
    (
        "enterprise",
        "Enterprise",
        "Everything, with limits and a price that fit a large organization.",
        ["reports", "screenshots", "ai"],
        10_000,
        100_000,
        None,
    ),
)


def upgrade() -> None:
    op.create_table(
        "billing_webhook_events",
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("digest", sa.String(length=64), nullable=False),
        sa.Column("event_id", sa.String(length=80), nullable=True),
        sa.Column("kind", sa.String(length=80), nullable=False),
        sa.Column("external_subscription_id", sa.String(length=80), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(length=80), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.CheckConstraint(
            "status IN ('waiting', 'done', 'ignored')",
            name=op.f("ck_billing_webhook_events_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_billing_webhook_events")),
        sa.UniqueConstraint(
            "provider", "digest", name=op.f("uq_billing_webhook_events_provider_digest")
        ),
    )
    op.create_index(
        op.f("ix_billing_webhook_events_status_received_at"),
        "billing_webhook_events",
        ["status", "received_at"],
        unique=False,
    )
    op.create_table(
        "subscription_plans",
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("is_public", sa.Boolean(), nullable=False),
        sa.Column("features", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("max_seats", sa.Integer(), nullable=True),
        sa.Column("storage_mb_per_seat", sa.Integer(), nullable=False),
        sa.Column("ai_tokens_per_seat", sa.Integer(), nullable=False),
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
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscription_plans")),
        sa.UniqueConstraint("key", name=op.f("uq_subscription_plans_key")),
    )
    op.create_table(
        "plan_prices",
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("interval", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("interval IN ('month', 'year')", name=op.f("ck_plan_prices_interval")),
        sa.CheckConstraint("amount >= 100", name=op.f("ck_plan_prices_amount")),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["subscription_plans.id"], name=op.f("fk_plan_prices_plan_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_prices")),
    )
    op.create_index(
        "uq_plan_prices_active",
        "plan_prices",
        ["plan_id", "interval"],
        unique=True,
        postgresql_where=sa.text("is_active"),
    )
    op.create_table(
        "usage_records",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("employees", sa.Integer(), nullable=False),
        sa.Column("storage_bytes", sa.BigInteger(), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=True),
        sa.Column("plan_name", sa.String(length=80), nullable=True),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_usage_records_organization_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("organization_id", "day", name=op.f("pk_usage_records")),
    )
    op.create_table(
        "provider_prices",
        sa.Column("price_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=80), nullable=False),
        sa.Column("external_id", sa.String(length=80), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["price_id"], ["plan_prices.id"], name=op.f("fk_provider_prices_price_id")
        ),
        sa.PrimaryKeyConstraint("price_id", "provider", name=op.f("pk_provider_prices")),
    )
    op.create_table(
        "subscriptions",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("plan_id", sa.UUID(), nullable=False),
        sa.Column("price_id", sa.UUID(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("seats", sa.Integer(), nullable=False),
        sa.Column("access_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("access_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("upfront_amount", sa.BigInteger(), nullable=False),
        sa.Column("cancel_at_end", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=True),
        sa.Column("external_id", sa.String(length=80), nullable=True),
        sa.Column("checkout_url", sa.String(length=500), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('trial', 'checkout', 'scheduled', 'active', 'past_due', 'ended')",
            name=op.f("ck_subscriptions_status"),
        ),
        sa.CheckConstraint(
            "access_until IS NULL OR access_from IS NOT NULL", name=op.f("ck_subscriptions_access")
        ),
        sa.CheckConstraint("seats >= 1", name=op.f("ck_subscriptions_seats")),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_subscriptions_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["plan_id"], ["subscription_plans.id"], name=op.f("fk_subscriptions_plan_id")
        ),
        sa.ForeignKeyConstraint(
            ["price_id"], ["plan_prices.id"], name=op.f("fk_subscriptions_price_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_subscriptions")),
        sa.UniqueConstraint(
            "provider", "external_id", name=op.f("uq_subscriptions_provider_external_id")
        ),
    )
    op.create_index(
        op.f("ix_subscriptions_organization_id_created_at"),
        "subscriptions",
        ["organization_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "invoices",
        sa.Column("organization_id", sa.UUID(), nullable=False),
        sa.Column("subscription_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("external_id", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_id", sa.String(length=80), nullable=True),
        sa.Column("url", sa.String(length=500), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_invoices_organization_id"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["subscription_id"],
            ["subscriptions.id"],
            name=op.f("fk_invoices_subscription_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_invoices")),
        sa.UniqueConstraint(
            "provider", "external_id", name=op.f("uq_invoices_provider_external_id")
        ),
    )
    op.create_index(
        op.f("ix_invoices_organization_id_issued_at"),
        "invoices",
        ["organization_id", "issued_at"],
        unique=False,
    )

    app_role = get_settings().db_app_role
    # The price list belongs to the platform. The application cannot change it by itself.
    for table in ("subscription_plans", "plan_prices"):
        op.execute(f"GRANT SELECT ON {table} TO {app_role}")
    op.execute(f"GRANT SELECT, INSERT ON provider_prices TO {app_role}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON billing_webhook_events TO {app_role}")
    for table in TENANT_TABLES:
        op.execute(f"GRANT SELECT, INSERT, UPDATE ON {table} TO {app_role}")
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} USING (organization_id = {ORG}) "
            f"WITH CHECK (organization_id = {ORG})"
        )
    # A webhook names only the subscription. This finds its organization, and nothing else.
    op.execute(
        "CREATE FUNCTION subscription_owner(provider_name text, external text) "
        "RETURNS TABLE (organization_id uuid, id uuid) LANGUAGE sql STABLE "
        "SECURITY DEFINER SET search_path = pg_catalog, pg_temp "
        "AS 'SELECT s.organization_id, s.id FROM public.subscriptions s "
        "WHERE s.provider = $1 AND s.external_id = $2'"
    )
    op.execute("REVOKE ALL ON FUNCTION subscription_owner(text, text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION subscription_owner(text, text) TO {app_role}")

    connection = op.get_bind()
    for position, (key, name, description, features, storage, tokens, month) in enumerate(PLANS):
        plan_id = connection.scalar(
            sa.text(
                "INSERT INTO subscription_plans (id, key, name, description, position, is_public, "
                "features, storage_mb_per_seat, ai_tokens_per_seat) VALUES (gen_random_uuid(), "
                ":key, :name, :description, :position, true, :features, :storage, :tokens) "
                "RETURNING id"
            ),
            {
                "key": key,
                "name": name,
                "description": description,
                "position": position,
                "features": features,
                "storage": storage,
                "tokens": tokens,
            },
        )
        for interval, amount in (("month", month), ("year", month and month * 10)):
            if amount:
                connection.execute(
                    sa.text(
                        "INSERT INTO plan_prices (id, plan_id, interval, amount, currency, "
                        "is_active) VALUES (gen_random_uuid(), :plan, :interval, :amount, 'INR', "
                        "true)"
                    ),
                    {"plan": plan_id, "interval": interval, "amount": amount},
                )
    # Organizations that exist already get the same trial as new ones, starting now.
    op.execute(
        "INSERT INTO subscriptions (id, organization_id, plan_id, status, seats, access_from, "
        "access_until, upfront_amount, cancel_at_end) SELECT gen_random_uuid(), o.id, p.id, "
        "'trial', 25, now(), now() + interval '14 days', 0, false "
        "FROM organizations o, subscription_plans p WHERE p.key = 'business'"
    )
    op.execute(
        "UPDATE roles SET permissions = permissions || '{billing.manage,billing.read}'::varchar[] "
        "WHERE is_system AND key IN ('owner', 'admin')"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE roles SET permissions = array_remove(array_remove(permissions, 'billing.manage'), "
        "'billing.read') WHERE is_system"
    )
    op.execute("DROP FUNCTION subscription_owner(text, text)")
    op.drop_index(op.f("ix_invoices_organization_id_issued_at"), table_name="invoices")
    op.drop_table("invoices")
    op.drop_index(op.f("ix_subscriptions_organization_id_created_at"), table_name="subscriptions")
    op.drop_table("subscriptions")
    op.drop_table("provider_prices")
    op.drop_table("usage_records")
    op.drop_index(
        "uq_plan_prices_active", table_name="plan_prices", postgresql_where=sa.text("is_active")
    )
    op.drop_table("plan_prices")
    op.drop_table("subscription_plans")
    op.drop_index(
        op.f("ix_billing_webhook_events_status_received_at"), table_name="billing_webhook_events"
    )
    op.drop_table("billing_webhook_events")
