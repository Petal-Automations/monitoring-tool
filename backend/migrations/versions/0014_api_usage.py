"""api usage

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0014"
down_revision: str | None = "0013"


def upgrade() -> None:
    # The default lets the version before this one keep writing during an upgrade.
    op.add_column(
        "usage_records",
        sa.Column("api_requests", sa.BigInteger(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("usage_records", "api_requests")
