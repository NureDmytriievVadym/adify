"""dispute decisions and requests for more evidence (ADY-032)

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-18 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048"
down_revision: str | Sequence[str] | None = "0047"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("dispute_refund_amount", sa.Numeric(10, 2), nullable=True))
    # Before ADY-032 the only decision was a full refund of the price.
    op.execute(
        "UPDATE orders SET dispute_refund_amount = price WHERE dispute_outcome = 'full_refund'"
    )
    op.create_table(
        "order_dispute_evidence_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dispute_id", sa.Uuid(), nullable=False),
        sa.Column("requested_by_id", sa.Uuid(), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dispute_id"],
            ["order_disputes.id"],
            name=op.f("fk_order_dispute_evidence_requests_dispute_id_order_disputes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_dispute_evidence_requests_requested_by_id_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_dispute_evidence_requests")),
    )
    op.create_index(
        op.f("ix_order_dispute_evidence_requests_dispute_id"),
        "order_dispute_evidence_requests",
        ["dispute_id"],
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_order_dispute_evidence_requests_dispute_id"),
        table_name="order_dispute_evidence_requests",
    )
    op.drop_table("order_dispute_evidence_requests")
    op.drop_column("orders", "dispute_refund_amount")
