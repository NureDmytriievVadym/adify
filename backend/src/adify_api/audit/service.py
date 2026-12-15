from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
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


@dataclass(frozen=True)
class AuditPage:
    items: list[AuditEntry]
    total: int


async def entries_page(
    session: AsyncSession,
    *,
    action: str | None = None,
    actor_id: UUID | None = None,
    target_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditPage:
    """FR-070, FR-116: the audit log, newest first, for the administrator page.

    The log is append-only and retained indefinitely; this query never changes it.
    """
    filters = []
    if action is not None:
        filters.append(AuditEntry.action == action)
    if actor_id is not None:
        filters.append(AuditEntry.actor_id == actor_id)
    if target_type is not None:
        filters.append(AuditEntry.target_type == target_type)

    total = await session.scalar(select(func.count()).select_from(AuditEntry).where(*filters))
    entries = await session.scalars(
        select(AuditEntry)
        .where(*filters)
        .order_by(AuditEntry.created_at.desc(), AuditEntry.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return AuditPage(items=list(entries), total=total or 0)
