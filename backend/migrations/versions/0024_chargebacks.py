"""chargebacks and frozen payouts

Revision ID: 0024
Revises: 0023
Create Date: 2026-12-06 18:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024"
down_revision: str | Sequence[str] | None = "0023"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PAYOUT_STATUSES = ("awaiting_iban", "scheduled", "frozen")


def _payout_status_check(statuses: tuple[str, ...]) -> None:
    op.drop_constraint(op.f("ck_payouts_payout_status"), "payouts", type_="check")
    listed = ", ".join(f"'{status}'" for status in statuses)
    op.create_check_constraint(op.f("ck_payouts_payout_status"), "payouts", f"status IN ({listed})")


def upgrade() -> None:
    op.create_table(
        "chargebacks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "open",
                "resolved",
                name="chargeback_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("opened_by_id", sa.Uuid(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_by_id", sa.Uuid(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_note", sa.String(length=1000), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_chargebacks_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["payment_id"], ["payments.id"], name=op.f("fk_chargebacks_payment_id_payments")
        ),
        sa.ForeignKeyConstraint(
            ["opened_by_id"], ["accounts.id"], name=op.f("fk_chargebacks_opened_by_id_accounts")
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by_id"],
            ["accounts.id"],
            name=op.f("fk_chargebacks_resolved_by_id_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chargebacks")),
    )
    op.create_index(op.f("ix_chargebacks_order_id"), "chargebacks", ["order_id"], unique=False)
    _payout_status_check(PAYOUT_STATUSES)


def downgrade() -> None:
    op.execute(
        "UPDATE payouts SET status = CASE WHEN iban IS NULL THEN 'awaiting_iban' "
        "ELSE 'scheduled' END WHERE status = 'frozen'"
    )
    _payout_status_check(PAYOUT_STATUSES[:2])
    op.drop_index(op.f("ix_chargebacks_order_id"), table_name="chargebacks")
    op.drop_table("chargebacks")
