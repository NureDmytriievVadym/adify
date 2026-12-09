"""FR-067, FR-068, FR-104 (ADY-038): moderators warn, suspend, or ban an account.

A warning is shown on the account page. A suspension blocks sign-in for the administrator's
suspension duration (FR-113) and ends by itself at the next sign-in after that time. A ban
is permanent and keeps the account's email and phone in ``account_bans``, so registration
with either is refused. Suspensions and bans end the account's sessions at once.

Appeals go to the support email and are reviewed by another moderator or an administrator:
a moderator cannot reinstate an account they suspended or banned themselves. Staff accounts
are managed by administrators on the staff page (ADY-052), not here. Every step is audited.
"""

import uuid
from datetime import datetime, timedelta

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountBan, AccountRole, AccountStatus
from adify_api.audit import service as audit
from adify_api.auth.models import RefreshToken
from adify_api.platform_settings.service import current_settings
from adify_api.sanctions.models import AccountSanction, SanctionKind

PARTICIPANT_ROLES = (AccountRole.CUSTOMER, AccountRole.PROVIDER)
TARGET = "account"
SEARCH_LIMIT = 50
AUDIT_ACTIONS = {
    SanctionKind.WARNING: "account.warned",
    SanctionKind.SUSPENSION: "account.suspended",
    SanctionKind.BAN: "account.banned",
    SanctionKind.REINSTATEMENT: "account.reinstated",
}


class SanctionError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


async def _target(session: AsyncSession, account_id: uuid.UUID, now: datetime) -> Account:
    account = await session.get(Account, account_id, with_for_update=True)
    if account is None:
        raise SanctionError(404, "account_not_found", "This account could not be found.")
    if account.role not in PARTICIPANT_ROLES:
        raise SanctionError(
            409,
            "staff_account",
            "Staff accounts are managed by administrators on the staff accounts page.",
        )
    account.end_served_suspension(now)
    return account


def _sanction(
    session: AsyncSession,
    actor: Account,
    account: Account,
    kind: SanctionKind,
    reason: str,
    now: datetime,
    ends_at: datetime | None = None,
) -> AccountSanction:
    sanction = AccountSanction(
        id=uuid.uuid4(),
        account_id=account.id,
        kind=kind,
        reason=reason,
        ends_at=ends_at,
        created_by_id=actor.id,
        created_by=actor,
        created_at=now,
    )
    session.add(sanction)
    details = {"reason": reason, "status": account.status.value}
    if ends_at is not None:
        details["ends_at"] = ends_at.isoformat()
    audit.record(session, actor, AUDIT_ACTIONS[kind], TARGET, str(account.id), details, at=now)
    return sanction


async def _end_sessions(session: AsyncSession, account: Account, now: datetime) -> None:
    # Sign-in is blocked by the status; revoking refresh tokens also ends current sessions.
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.account_id == account.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


def _ensure_not_banned(account: Account) -> None:
    if account.status == AccountStatus.BANNED:
        raise SanctionError(409, "account_banned", "This account is already banned.")


async def warn(
    session: AsyncSession, actor: Account, account_id: uuid.UUID, reason: str, now: datetime
) -> Account:
    """FR-067: a warning the user sees on their account page."""
    account = await _target(session, account_id, now)
    _ensure_not_banned(account)
    _sanction(session, actor, account, SanctionKind.WARNING, reason, now)
    await session.commit()
    return account


async def suspend(
    session: AsyncSession, actor: Account, account_id: uuid.UUID, reason: str, now: datetime
) -> Account:
    """FR-067: no sign-in for the suspension duration; access returns by itself after it."""
    account = await _target(session, account_id, now)
    _ensure_not_banned(account)
    if account.status == AccountStatus.SUSPENDED:
        raise SanctionError(409, "account_suspended", "This account is already suspended.")
    days = (await current_settings(session)).suspension_days
    account.status = AccountStatus.SUSPENDED
    account.suspended_until = now + timedelta(days=days)
    await _end_sessions(session, account, now)
    _sanction(
        session, actor, account, SanctionKind.SUSPENSION, reason, now, account.suspended_until
    )
    await session.commit()
    return account


async def ban(
    session: AsyncSession, actor: Account, account_id: uuid.UUID, reason: str, now: datetime
) -> Account:
    """FR-068: a permanent ban; the email and phone cannot register again."""
    account = await _target(session, account_id, now)
    _ensure_not_banned(account)
    account.status = AccountStatus.BANNED
    account.suspended_until = None
    session.add(AccountBan(account_id=account.id, email=account.email, phone=account.phone))
    await _end_sessions(session, account, now)
    _sanction(session, actor, account, SanctionKind.BAN, reason, now)
    await session.commit()
    return account


async def reinstate(
    session: AsyncSession, actor: Account, account_id: uuid.UUID, reason: str, now: datetime
) -> Account:
    """An appeal upheld: lift a suspension early or a ban, by someone else than who set it."""
    account = await _target(session, account_id, now)
    if account.status == AccountStatus.ACTIVE:
        raise SanctionError(409, "account_active", "This account is not suspended or banned.")
    latest = await session.scalar(
        select(AccountSanction)
        .where(
            AccountSanction.account_id == account.id,
            AccountSanction.kind.in_((SanctionKind.SUSPENSION, SanctionKind.BAN)),
        )
        .order_by(AccountSanction.created_at.desc())
        .limit(1)
    )
    if (
        latest is not None
        and latest.created_by_id == actor.id
        and actor.role != AccountRole.ADMINISTRATOR
    ):
        raise SanctionError(
            403,
            "different_moderator_required",
            "Another moderator or an administrator reviews this appeal, not the moderator "
            "who imposed it.",
        )
    account.status = AccountStatus.ACTIVE
    account.suspended_until = None
    await session.execute(delete(AccountBan).where(AccountBan.account_id == account.id))
    _sanction(session, actor, account, SanctionKind.REINSTATEMENT, reason, now)
    await session.commit()
    return account


async def find_accounts(session: AsyncSession, query: str) -> list[Account]:
    """Customers and providers by name, email, or phone; the newest first."""
    statement = select(Account).where(Account.role.in_(PARTICIPANT_ROLES))
    if query := query.strip():
        pattern = f"%{query.lower()}%"
        statement = statement.where(
            or_(
                func.lower(Account.display_name).like(pattern),
                func.lower(Account.email).like(pattern),
                Account.phone.like(f"%{query.replace(' ', '')}%"),
            )
        )
    return list(
        await session.scalars(statement.order_by(Account.created_at.desc()).limit(SEARCH_LIMIT))
    )


async def get_account(session: AsyncSession, account_id: uuid.UUID) -> Account:
    account = await session.get(Account, account_id)
    if account is None or account.role not in PARTICIPANT_ROLES:
        raise SanctionError(404, "account_not_found", "This account could not be found.")
    return account


async def history(session: AsyncSession, account_id: uuid.UUID) -> list[AccountSanction]:
    """Every moderation step for an account, the newest first."""
    return list(
        await session.scalars(
            select(AccountSanction)
            .where(AccountSanction.account_id == account_id)
            .order_by(AccountSanction.created_at.desc())
        )
    )


async def warnings_for(session: AsyncSession, account: Account) -> list[AccountSanction]:
    """FR-067: the warnings the account's owner sees, the newest first."""
    return [s for s in await history(session, account.id) if s.kind == SanctionKind.WARNING]
