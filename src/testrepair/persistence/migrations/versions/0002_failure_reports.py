"""Store a root-cause report for each diagnosed pytest execution."""

from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "failure_reports",
        sa.Column("execution_id", sa.Integer(), nullable=False),
        sa.Column("analysis_id", sa.String(), nullable=False),
        sa.Column("diagnostic_count", sa.Integer(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint("diagnostic_count >= 0", name="valid_diagnostic_count"),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["execution_id"], ["test_executions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("execution_id"),
    )
    op.create_index("ix_failure_reports_analysis_id", "failure_reports", ["analysis_id"])


def downgrade() -> None:
    op.drop_index("ix_failure_reports_analysis_id", table_name="failure_reports")
    op.drop_table("failure_reports")
