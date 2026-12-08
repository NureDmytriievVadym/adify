"""order price changes, charged payment amounts, and price-change refunds

Revision ID: 0034
Revises: 0033
Create Date: 2026-12-08 20:00:00.000000

Builds on ADY-029 (0033): its refunds record the partial refunds of a lower price.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034"
down_revision: str | Sequence[str] | None = "0033"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The refund reasons of 0033 (ADY-029).
REASONS = ("order_ended", "late_payment", "dispute_refund")


def upgrade() -> None:
    op.create_table(
        "order_price_changes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("old_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("new_price", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "accepted",
                "declined",
                "withdrawn",
                "closed",
                name="price_change_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("proposed_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "proposed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("answered_by_id", sa.Uuid(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("amount_due", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.Column("refunded_amount", sa.Numeric(precision=10, scale=2), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_order_price_changes_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["proposed_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_price_changes_proposed_by_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["answered_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_price_changes_answered_by_id_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_price_changes")),
    )
    op.create_index(
        op.f("ix_order_price_changes_order_id"), "order_price_changes", ["order_id"], unique=False
    )
    op.add_column(
        "payments", sa.Column("charged_amount", sa.Numeric(precision=10, scale=2), nullable=True)
    )
    # A charge made before this migration was the whole invoice.
    op.execute("UPDATE payments SET charged_amount = amount WHERE status = 'success'")
    # ADY-029's refunds gain the price-change reason (a partial refund or a released hold).
    op.drop_constraint(op.f("ck_refunds_refund_reason"), "refunds", type_="check")
    op.create_check_constraint(
        op.f("ck_refunds_refund_reason"),
        "refunds",
        sa.column("reason").in_(REASONS + ("price_change",)),
    )


def downgrade() -> None:
    op.execute("DELETE FROM refunds WHERE reason = 'price_change'")
    op.drop_constraint(op.f("ck_refunds_refund_reason"), "refunds", type_="check")
    op.create_check_constraint(
        op.f("ck_refunds_refund_reason"), "refunds", sa.column("reason").in_(REASONS)
    )
    op.drop_column("payments", "charged_amount")
    op.drop_index(op.f("ix_order_price_changes_order_id"), table_name="order_price_changes")
    op.drop_table("order_price_changes")
