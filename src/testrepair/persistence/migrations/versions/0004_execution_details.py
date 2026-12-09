"""Preserve build and report provenance on existing execution records."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("test_executions", "test_case_results"):
        op.add_column(table, sa.Column("details", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))


def downgrade() -> None:
    for table in ("test_case_results", "test_executions"):
        op.drop_column(table, "details")
