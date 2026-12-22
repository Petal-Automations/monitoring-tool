"""live state

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"


def upgrade() -> None:
    op.add_column(
        "devices", sa.Column("stopped", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("devices", sa.Column("doing", sa.String(length=10), nullable=True))
    op.add_column("devices", sa.Column("doing_since", sa.DateTime(timezone=True), nullable=True))
    op.add_column("devices", sa.Column("program", sa.String(length=253), nullable=True))
    op.add_column("devices", sa.Column("website", sa.String(length=253), nullable=True))

    op.alter_column("devices", "stopped", server_default=None)


def downgrade() -> None:
    op.drop_column("devices", "website")
    op.drop_column("devices", "program")
    op.drop_column("devices", "doing_since")
    op.drop_column("devices", "doing")
    op.drop_column("devices", "stopped")
