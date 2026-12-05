"""Persist content removals; their audit entries go to audit_log (ADY-039).

Revision ID: 0027
Revises: 0026
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027"
down_revision: str | Sequence[str] | None = "0026"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("listings", sa.Column("moderated_at", sa.DateTime(timezone=True)))
    op.add_column("participant_reviews", sa.Column("deleted_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("participant_reviews", "deleted_at")
    op.drop_column("listings", "moderated_at")
