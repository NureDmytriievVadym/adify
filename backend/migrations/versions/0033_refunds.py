"""refunds and the full-refund dispute decision (ADY-029)

Revision ID: 0033
Revises: 0032
Create Date: 2026-12-08 18:00:00.000000

Depends on 0030 (the order disputes table); follows 0031–0032 (notifications, ADY-044/066).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0033"
down_revision: str | Sequence[str] | None = "0032"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _enum(name: str, *values: str) -> sa.Enum:
    return sa.Enum(*values, name=name, native_enum=False, create_constraint=True, length=20)


def upgrade() -> None:
    op.add_column("payments", sa.Column("masked_pan", sa.String(length=32), nullable=True))
    op.create_table(
        "refunds",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("kind", _enum("refund_kind", "hold_release", "charge_refund"), nullable=False),
        sa.Column(
            "status", _enum("refund_status", "pending", "succeeded", "failed"), nullable=False
        ),
        sa.Column(
            "reason",
            _enum("refund_reason", "order_ended", "late_payment", "dispute_refund"),
            nullable=False,
        ),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("masked_pan", sa.String(length=32), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_refunds_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"],
            ["payments.id"],
            name=op.f("fk_refunds_payment_id_payments"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_refunds")),
    )
    op.create_index(op.f("ix_refunds_order_id"), "refunds", ["order_id"], unique=False)
    op.create_index(op.f("ix_refunds_payment_id"), "refunds", ["payment_id"], unique=False)
    op.add_column("orders", sa.Column("dispute_outcome", sa.String(length=40), nullable=True))
    op.add_column(
        "order_disputes", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("order_disputes", sa.Column("resolved_by_id", sa.Uuid(), nullable=True))
    op.add_column("order_disputes", sa.Column("resolution_note", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_order_disputes_resolved_by_id_accounts"),
        "order_disputes",
        "accounts",
        ["resolved_by_id"],
        ["id"],
    )
    # Holds released before this story (cancel, reject, timeouts) become finished refunds,
    # so their orders show where the money went.
    op.execute(
        """
        INSERT INTO refunds (id, order_id, payment_id, kind, status, reason, amount,
                             created_at, completed_at)
        SELECT gen_random_uuid(), p.order_id, p.id,
               CASE WHEN o.work_started_at IS NULL THEN 'hold_release' ELSE 'charge_refund' END,
               'succeeded', 'order_ended', p.amount,
               COALESCE(o.canceled_at, p.created_at), COALESCE(o.canceled_at, p.created_at)
        FROM payments p JOIN orders o ON o.id = p.order_id
        WHERE p.status = 'reversed'
        """
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_order_disputes_resolved_by_id_accounts"), "order_disputes", type_="foreignkey"
    )
    op.drop_column("order_disputes", "resolution_note")
    op.drop_column("order_disputes", "resolved_by_id")
    op.drop_column("order_disputes", "resolved_at")
    op.drop_column("orders", "dispute_outcome")
    op.drop_index(op.f("ix_refunds_payment_id"), table_name="refunds")
    op.drop_index(op.f("ix_refunds_order_id"), table_name="refunds")
    op.drop_table("refunds")
    op.drop_column("payments", "masked_pan")
