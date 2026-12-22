"""platform numbers

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

from app.core.config import get_settings

revision: str = "0013"
down_revision: str | None = "0012"

# Only counts over all organizations, for the monitoring of the server.
CREATE = """
CREATE FUNCTION platform_numbers() RETURNS TABLE (
    computers_online bigint, computers_silent bigint, computers_behind bigint,
    screenshots_unconfirmed bigint, emails_waiting bigint, emails_failed bigint,
    database_connections bigint, database_connections_max bigint
) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
    SELECT
        count(*) FILTER (WHERE last_seen_at > now() - interval '3 minutes'),
        count(*) FILTER (WHERE last_seen_at BETWEEN now() - interval '1 hour'
            AND now() - interval '3 minutes'),
        count(*) FILTER (WHERE last_seen_at > now() - interval '3 minutes'
            AND pending_events > 500),
        (SELECT count(*) FROM screenshots WHERE status = 'waiting'
            AND created_at BETWEEN now() - interval '1 day' AND now() - interval '15 minutes'),
        (SELECT count(*) FROM notifications WHERE email = 'waiting'
            AND send_after < now() - interval '10 minutes'),
        (SELECT count(*) FROM notifications WHERE email = 'failed'
            AND created_at > now() - interval '1 day'),
        (SELECT coalesce(sum(numbackends), 0)::bigint FROM pg_stat_database),
        current_setting('max_connections')::bigint
    FROM devices WHERE revoked_at IS NULL AND NOT stopped
$$
"""


def upgrade() -> None:
    # Monitoring asks every few seconds, and nearly all rows are complete.
    op.create_index(
        "ix_screenshots_unconfirmed",
        "screenshots",
        ["created_at"],
        postgresql_where=sa.text("status = 'waiting'"),
    )
    op.create_index(
        "ix_notifications_failed",
        "notifications",
        ["created_at"],
        postgresql_where=sa.text("email = 'failed'"),
    )
    op.execute(CREATE)
    op.execute("REVOKE ALL ON FUNCTION platform_numbers() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION platform_numbers() TO {get_settings().db_app_role}")


def downgrade() -> None:
    op.execute("DROP FUNCTION platform_numbers()")
    op.drop_index("ix_notifications_failed", "notifications")
    op.drop_index("ix_screenshots_unconfirmed", "screenshots")
