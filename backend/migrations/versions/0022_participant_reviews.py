"""Create participant reviews

Revision ID: 0022
Revises: 0016
Create Date: 2026-12-01 16:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "participant_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], ["accounts.id"]),
        sa.ForeignKeyConstraint(["target_id"], ["accounts.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("order_id", "author_id", name="uq_participant_review_author"),
    )
    op.create_index("ix_participant_reviews_order_id", "participant_reviews", ["order_id"])
    op.create_index("ix_participant_reviews_author_id", "participant_reviews", ["author_id"])
    op.create_index("ix_participant_reviews_target_id", "participant_reviews", ["target_id"])


def downgrade() -> None:
    op.drop_index("ix_participant_reviews_target_id", table_name="participant_reviews")
    op.drop_index("ix_participant_reviews_author_id", table_name="participant_reviews")
    op.drop_index("ix_participant_reviews_order_id", table_name="participant_reviews")
    op.drop_table("participant_reviews")
