"""Persist the reason a moderator rejected a report."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0037"
down_revision: str | Sequence[str] | None = "0036"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("moderation_reports", sa.Column("rejection_reason", sa.Text()))


def downgrade() -> None:
    op.drop_column("moderation_reports", "rejection_reason")
