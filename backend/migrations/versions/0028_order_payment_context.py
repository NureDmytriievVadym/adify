"""order payment context for additional payments

Revision ID: 0028
Revises: 0027
Create Date: 2026-12-04 16:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | Sequence[str] | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column(
            "payment_context",
            sa.Enum(
                "initial",
                "additional",
                name="payment_context",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            server_default="initial",
            nullable=False,
        ),
    )
    op.add_column(
        "orders",
        sa.Column(
            "payment_return_status",
            sa.Enum(
                "awaiting_payment",
                "paid",
                "in_progress",
                "in_review",
                "disputed",
                "done",
                "canceled",
                "rejected",
                name="order_payment_return_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "orders",
        sa.Column("additional_amount_due", sa.Numeric(precision=10, scale=2), nullable=True),
    )
    op.alter_column("orders", "payment_context", server_default=None)


def downgrade() -> None:
    op.drop_column("orders", "additional_amount_due")
    op.drop_column("orders", "payment_return_status")
    op.drop_column("orders", "payment_context")
