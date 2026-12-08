"""order disputes

Revision ID: 0029
Revises: 0028
Create Date: 2026-12-08 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029"
down_revision: str | Sequence[str] | None = "0028"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_disputes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("opened_by_id", sa.Uuid(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_order_disputes_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["opened_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_disputes_opened_by_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["order_evidence.id"],
            name=op.f("fk_order_disputes_evidence_id_order_evidence"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_disputes")),
        sa.UniqueConstraint("order_id", name=op.f("uq_order_disputes_order_id")),
    )
    op.create_index(
        op.f("ix_order_disputes_opened_by_id"), "order_disputes", ["opened_by_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_order_disputes_opened_by_id"), table_name="order_disputes")
    op.drop_table("order_disputes")
