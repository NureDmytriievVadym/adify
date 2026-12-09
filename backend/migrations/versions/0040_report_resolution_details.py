"""Store the result of a resolved report."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0040"
down_revision: str | Sequence[str] | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "moderation_reports", sa.Column("resolution_details", sa.Text()), if_not_exists=True
    )


def downgrade() -> None:
    op.drop_column("moderation_reports", "resolution_details")
