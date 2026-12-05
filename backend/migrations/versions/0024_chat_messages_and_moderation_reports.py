"""Create chat messages and the moderation report queue.

Revision ID: 0024
Revises: 0018
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | Sequence[str] | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_legacy_reports() -> bool:
    if op.get_context().as_sql:
        return False
    inspector = sa.inspect(op.get_bind())
    return inspector.has_table("moderation_reports") and any(
        column["name"] == "resolved_at" for column in inspector.get_columns("moderation_reports")
    )


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "chat_id", sa.Uuid(), sa.ForeignKey("chats.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("text", sa.String(4000), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_chat_messages_chat_id_created_at", "chat_messages", ["chat_id", "created_at"]
    )

    if _has_legacy_reports():
        op.add_column("moderation_reports", sa.Column("target_text", sa.Text()))
        op.alter_column("moderation_reports", "status", server_default="open")
    else:
        _create_reports_table()
    op.create_index(
        "ix_moderation_reports_status_created_at", "moderation_reports", ["status", "created_at"]
    )


def _create_reports_table() -> None:
    target = sa.Enum(
        "listing",
        "message",
        "review",
        "account",
        name="report_target",
        native_enum=False,
        create_constraint=True,
        length=20,
    )
    reason = sa.Enum(
        "fraud",
        "illegal_content",
        "spam",
        "harassment",
        "other",
        name="report_reason",
        native_enum=False,
        create_constraint=True,
        length=20,
    )
    op.create_table(
        "moderation_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("author_id", sa.Uuid(), sa.ForeignKey("accounts.id"), nullable=False),
        sa.Column("target_type", target, nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("target_text", sa.Text()),
        sa.Column("reason", reason, nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_moderation_reports_author_id", "moderation_reports", ["author_id"])


def downgrade() -> None:
    if _has_legacy_reports():
        op.drop_index("ix_moderation_reports_status_created_at", table_name="moderation_reports")
        op.alter_column("moderation_reports", "status", server_default=None)
        op.drop_column("moderation_reports", "target_text")
    else:
        op.drop_table("moderation_reports")
    op.drop_table("chat_messages")
