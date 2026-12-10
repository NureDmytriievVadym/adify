"""dispute counter-evidence period (ADY-031)

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-10 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044"
down_revision: str | Sequence[str] | None = "0043"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "order_disputes",
        sa.Column("evidence_due_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Disputes opened before the counter-evidence period existed can be decided at once.
    op.execute("UPDATE order_disputes SET evidence_due_at = created_at")
    op.alter_column("order_disputes", "evidence_due_at", nullable=False)
    op.create_table(
        "order_dispute_counter_evidence",
        sa.Column("dispute_id", sa.Uuid(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["dispute_id"],
            ["order_disputes.id"],
            name=op.f("fk_order_dispute_counter_evidence_dispute_id_order_disputes"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id"],
            ["order_evidence.id"],
            name=op.f("fk_order_dispute_counter_evidence_evidence_id_order_evidence"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "dispute_id", "evidence_id", name=op.f("pk_order_dispute_counter_evidence")
        ),
    )


def downgrade() -> None:
    op.drop_table("order_dispute_counter_evidence")
    op.drop_column("order_disputes", "evidence_due_at")
