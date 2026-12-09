"""Copy earlier content removal records into the shared audit log."""

from collections.abc import Sequence

from alembic import op

revision: str = "0043"
down_revision: str | Sequence[str] | None = "0042"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Keep the original rows: the legacy table did not require a retained actor account.
    op.execute(
        """
        INSERT INTO audit_log (id, actor_id, action, target_type, target_id, details, created_at)
        SELECT legacy.id, legacy.actor_id,
               CASE legacy.action
                   WHEN 'remove_listing' THEN 'moderation.listing_removed'
                   WHEN 'remove_review' THEN 'moderation.review_removed'
                   ELSE legacy.action
               END,
               legacy.target_type, CAST(legacy.target_id AS text),
               json_build_object('legacy_action', legacy.action), legacy.created_at
        FROM moderation_actions AS legacy
        JOIN accounts AS actor ON actor.id = legacy.actor_id
        ON CONFLICT (id) DO NOTHING
        """
    )


def downgrade() -> None:
    # The earlier schema already supports these records. Keep both sets of audit history.
    pass
