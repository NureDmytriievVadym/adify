"""Persist content removals and their moderation audit records.

Revision ID: 0035
Revises: 0034
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0035"
down_revision: str | Sequence[str] | None = "0034"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("listings", sa.Column("moderated_at", sa.DateTime(timezone=True)))
    op.add_column("participant_reviews", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.create_table(
        "moderation_actions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("actor_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("target_type", sa.String(20), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_moderation_actions_target", "moderation_actions", ["target_type", "target_id"]
    )


def downgrade() -> None:
    op.drop_table("moderation_actions")
    op.drop_column("participant_reviews", "deleted_at")
    op.drop_column("listings", "moderated_at")
