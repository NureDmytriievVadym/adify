"""dispute counter-evidence reminders (ADY-060)

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-20 12:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051"
down_revision: str | Sequence[str] | None = "0050"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_disputes",
        sa.Column("evidence_reminder_for", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("order_disputes", "evidence_reminder_for")
