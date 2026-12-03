from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit.models import AuditEntry


def record(
    session: AsyncSession,
    actor: Account,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any] | None = None,
    at: datetime | None = None,
) -> AuditEntry:
    """Add an audit entry to the session; the caller commits it with the change it records,
    so an action is never saved without its entry, or the other way round.

    Entries for one action, such as several settings saved together, share ``at``.
    """
    entry = AuditEntry(
        actor_id=actor.id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        created_at=at or datetime.now(UTC),
    )
    session.add(entry)
    return entry
