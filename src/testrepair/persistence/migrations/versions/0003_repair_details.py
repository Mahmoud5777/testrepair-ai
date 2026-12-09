"""Add workflow metadata to the existing patch and validation records."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("patches", "validations"):
        op.add_column(table, sa.Column("details", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))


def downgrade() -> None:
    for table in ("validations", "patches"):
        op.drop_column(table, "details")
