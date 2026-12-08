"""order price changes and charged/refunded payment amounts

Revision ID: 0032
Revises: 0031
Create Date: 2026-12-08 20:00:00.000000

ADY-024 is ordered after the disputes migration fix (0030) and ADY-029 (0031); adjust
``down_revision`` if they merge in a different order.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032"
down_revision: str | Sequence[str] | None = "0031"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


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
    op.add_column(
        "payments",
        sa.Column(
            "refunded_amount",
            sa.Numeric(precision=10, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.alter_column("payments", "refunded_amount", server_default=None)
    # A charge made before this migration was the whole invoice.
    op.execute("UPDATE payments SET charged_amount = amount WHERE status = 'success'")


def downgrade() -> None:
    op.drop_column("payments", "refunded_amount")
    op.drop_column("payments", "charged_amount")
    op.drop_index(op.f("ix_order_price_changes_order_id"), table_name="order_price_changes")
    op.drop_table("order_price_changes")
