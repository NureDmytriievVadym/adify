"""order destination link

Revision ID: 0017
Revises: 0016
Create Date: 2026-11-30 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017"
down_revision: str | Sequence[str] | None = "0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("destination_url", sa.String(length=2048), nullable=True))


def downgrade() -> None:
    op.drop_column("orders", "destination_url")
