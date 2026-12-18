"""Record which protected files are stored in R2."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import context, op

revision: str = "0044"
down_revision: str | Sequence[str] | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLES = (
    "order_creatives",
    "order_creative_replacements",
    "order_evidence_files",
    "chat_message_attachments",
)
CHAT = "chat_message_attachments"
STORAGE_CHECK = "ck_chat_message_attachments_one_storage_location"


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("r2_key", sa.String(100), nullable=True))
    op.alter_column(CHAT, "payload", existing_type=sa.LargeBinary(), nullable=True)
    op.create_check_constraint(op.f(STORAGE_CHECK), CHAT, "(payload IS NULL) <> (r2_key IS NULL)")


def downgrade() -> None:
    if context.is_offline_mode():
        raise RuntimeError("This downgrade needs a live database to check for R2 files.")
    for table in TABLES:
        if (
            op.get_bind()
            .execute(sa.text(f"SELECT 1 FROM {table} WHERE r2_key IS NOT NULL LIMIT 1"))
            .first()
        ):
            raise RuntimeError("Move R2 files back before downgrading private file storage.")
    op.drop_constraint(op.f(STORAGE_CHECK), CHAT, type_="check")
    op.alter_column(CHAT, "payload", existing_type=sa.LargeBinary(), nullable=False)
    for table in TABLES:
        op.drop_column(table, "r2_key")
