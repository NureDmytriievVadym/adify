"""Add stable public profile addresses.

Revision ID: 0018
Revises: 0017
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from adify_api.accounts.profile_slugs import available_slug, profile_slug_base

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("public_slug", sa.String(100)))
    accounts = sa.table(
        "accounts",
        sa.column("id", sa.Uuid()),
        sa.column("display_name", sa.String()),
        sa.column("created_at", sa.DateTime()),
        sa.column("public_slug", sa.String()),
    )
    connection = op.get_bind()
    if not op.get_context().as_sql:
        occupied: set[str] = set()
        rows = connection.execute(
            sa.select(accounts.c.id, accounts.c.display_name).order_by(
                accounts.c.created_at, accounts.c.id
            )
        ).all()
        for account_id, display_name in rows:
            slug = available_slug(profile_slug_base(display_name), occupied)
            connection.execute(
                accounts.update().where(accounts.c.id == account_id).values(public_slug=slug)
            )
            occupied.add(slug)
    op.create_unique_constraint("uq_accounts_public_slug", "accounts", ["public_slug"])


def downgrade() -> None:
    op.drop_constraint("uq_accounts_public_slug", "accounts", type_="unique")
    op.drop_column("accounts", "public_slug")
