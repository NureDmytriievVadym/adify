"""Track unread private chat messages.

Revision ID: 0021
Revises: 0020
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("chat_messages", sa.Column("read_at", sa.DateTime(timezone=True)))
    op.execute("UPDATE chat_messages SET read_at = created_at")
    op.create_index(
        "ix_chat_messages_unread_chat_id",
        "chat_messages",
        ["chat_id"],
        postgresql_where=sa.text("read_at IS NULL"),
        sqlite_where=sa.text("read_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_chat_messages_unread_chat_id", table_name="chat_messages")
    op.drop_column("chat_messages", "read_at")
