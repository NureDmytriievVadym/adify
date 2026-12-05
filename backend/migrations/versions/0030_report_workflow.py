"""Preserve existing dismissals with the SRS status and reason names."""

from collections.abc import Sequence

from alembic import op

revision: str = "0030"
down_revision: str | Sequence[str] | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("moderation_reports", "rejection_reason", new_column_name="dismissal_reason")
    op.execute("UPDATE moderation_reports SET status = 'dismissed' WHERE status = 'rejected'")


def downgrade() -> None:
    op.execute("UPDATE moderation_reports SET status = 'rejected' WHERE status = 'dismissed'")
    op.alter_column("moderation_reports", "dismissal_reason", new_column_name="rejection_reason")
