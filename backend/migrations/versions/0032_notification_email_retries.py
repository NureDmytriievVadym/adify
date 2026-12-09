"""notification email retries

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-08 20:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notifications", sa.Column("next_email_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        op.f("ix_notifications_next_email_at"), "notifications", ["next_email_at"], unique=False
    )
    # Emails that failed before retries existed are tried again on the next run.
    op.execute("UPDATE notifications SET next_email_at = now() WHERE email_status = 'failed'")


def downgrade() -> None:
    op.drop_index(op.f("ix_notifications_next_email_at"), table_name="notifications")
    op.drop_column("notifications", "next_email_at")
