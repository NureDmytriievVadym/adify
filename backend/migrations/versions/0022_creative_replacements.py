"""creative replacements

Revision ID: 0022
Revises: 0021
Create Date: 2026-12-08 15:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022"
down_revision: str | Sequence[str] | None = "0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_creative_replacements",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("order_id", sa.Uuid(), nullable=False),
        sa.Column("creative_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=True),
        sa.Column("content_type", sa.String(length=100), nullable=True),
        sa.Column("size", sa.Integer(), nullable=True),
        sa.Column("checksum", sa.String(length=64), nullable=False),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("duration_seconds", sa.Float(), nullable=True),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "agreed",
                "declined",
                "withdrawn",
                name="creative_replacement_status",
                native_enum=False,
                create_constraint=True,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("requested_by_id", sa.Uuid(), nullable=False),
        sa.Column(
            "requested_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("answered_by_id", sa.Uuid(), nullable=True),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("agreed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_creative_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(
            ["order_id"],
            ["orders.id"],
            name=op.f("fk_order_creative_replacements_order_id_orders"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["creative_id"],
            ["order_creatives.id"],
            name=op.f("fk_order_creative_replacements_creative_id_order_creatives"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["new_creative_id"],
            ["order_creatives.id"],
            name=op.f("fk_order_creative_replacements_new_creative_id_order_creatives"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["requested_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_creative_replacements_requested_by_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["answered_by_id"],
            ["accounts.id"],
            name=op.f("fk_order_creative_replacements_answered_by_id_accounts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_order_creative_replacements")),
    )
    op.create_index(
        op.f("ix_order_creative_replacements_order_id"),
        "order_creative_replacements",
        ["order_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_order_creative_replacements_creative_id"),
        "order_creative_replacements",
        ["creative_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        op.f("ix_order_creative_replacements_creative_id"),
        table_name="order_creative_replacements",
    )
    op.drop_index(
        op.f("ix_order_creative_replacements_order_id"),
        table_name="order_creative_replacements",
    )
    op.drop_table("order_creative_replacements")
