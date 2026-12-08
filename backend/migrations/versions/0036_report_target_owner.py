"""Keep the reported user's ID when the reported object is removed."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0036"
down_revision: str | Sequence[str] | None = "0035"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("moderation_reports", sa.Column("target_owner_id", sa.Uuid()))
    op.execute(
        """
        UPDATE moderation_reports
        SET target_owner_id = CASE target_type
            WHEN 'listing' THEN (
                SELECT owner_id FROM listings WHERE id = moderation_reports.target_id
            )
            WHEN 'message' THEN (
                SELECT author_id FROM chat_messages WHERE id = moderation_reports.target_id
            )
            WHEN 'review' THEN (
                SELECT author_id FROM participant_reviews WHERE id = moderation_reports.target_id
            )
            WHEN 'account' THEN target_id
        END
        """
    )
    op.create_index(
        "ix_moderation_reports_target",
        "moderation_reports",
        ["target_type", "target_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_moderation_reports_target", table_name="moderation_reports")
    op.drop_column("moderation_reports", "target_owner_id")
