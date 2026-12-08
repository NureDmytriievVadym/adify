"""FR-109–FR-112: administrators manage moderator and administrator accounts.

Only two doors create staff accounts: the deployment bootstrap for the first administrator,
and an existing administrator through the staff endpoints. Public registration accepts
customers and providers only.

Deactivation uses the account status ``suspended`` and records the staff-specific time in
``deactivated_at``. A moderation suspension leaves ``deactivated_at`` empty, so the staff
panel cannot accidentally reactivate a user a moderator suspended.

Every change is audited (FR-116, NFR-SEC-005) with the acting administrator and the old and
new account state. The last active administrator cannot be deactivated (FR-112); the check
locks the active administrators so two concurrent actions cannot leave the platform without
one.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountRole, AccountStatus
from adify_api.accounts.service import taken_contacts
from adify_api.audit import service as audit
from adify_api.audit.models import AuditEntry
from adify_api.auth.models import PasswordResetToken, RefreshToken
from adify_api.core.config import get_settings
from adify_api.core.security import hash_password, hash_token, new_token
from adify_api.staff.schemas import StaffCreate

STAFF_ROLES = (AccountRole.MODERATOR, AccountRole.ADMINISTRATOR)
TARGET = "staff_account"
CREATED = "staff_account.created"
BOOTSTRAPPED = "staff_account.bootstrapped"
DEACTIVATED = "staff_account.deactivated"
REACTIVATED = "staff_account.reactivated"
PASSWORD_RESET = "staff_account.password_reset_requested"
STAFF_ACTIONS = (CREATED, BOOTSTRAPPED, DEACTIVATED, REACTIVATED, PASSWORD_RESET)


class StaffError(Exception):
    """``field`` is the request-body field the message belongs to, when there is one."""

    def __init__(self, status_code: int, type_: str, msg: str, field: str | None = None) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg
        self.field = field


@dataclass(frozen=True)
class StaffRow:
    account: Account
    last_active_administrator: bool


def _state(account: Account) -> dict[str, str | None]:
    return {
        "display_name": account.display_name,
        "email": account.email,
        "phone": account.phone,
        "role": account.role.value,
        "status": account.status.value,
    }


def _conflict(field: str, type_: str, msg: str) -> StaffError:
    return StaffError(409, type_, msg, field)


async def _get_staff(
    session: AsyncSession, account_id: uuid.UUID, *, lock: bool = False
) -> Account:
    query = select(Account).where(Account.id == account_id)
    if lock:
        query = query.with_for_update()
    account = await session.scalar(query)
    if account is None or account.role not in STAFF_ROLES:
        raise StaffError(404, "staff_not_found", "This staff account could not be found.")
    return account


async def _lock_active_administrators(session: AsyncSession) -> None:
    """Serialize deactivations so two cannot remove the last two administrators at once."""
    await session.scalars(
        select(Account.id)
        .where(
            Account.role == AccountRole.ADMINISTRATOR,
            Account.status == AccountStatus.ACTIVE,
        )
        .order_by(Account.id)
        .with_for_update()
    )


async def _active_administrator_count(session: AsyncSession) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(Account)
            .where(
                Account.role == AccountRole.ADMINISTRATOR,
                Account.status == AccountStatus.ACTIVE,
            )
        )
        or 0
    )


async def list_staff(session: AsyncSession) -> list[StaffRow]:
    """Every moderator and administrator, administrators first, then by name."""
    rows = list(
        await session.scalars(
            select(Account)
            .where(Account.role.in_(STAFF_ROLES))
            .order_by(
                case((Account.role == AccountRole.ADMINISTRATOR, 0), else_=1),
                Account.display_name,
            )
        )
    )
    only_administrator = await _active_administrator_count(session) == 1
    return [
        StaffRow(
            account=account,
            last_active_administrator=(
                only_administrator
                and account.role == AccountRole.ADMINISTRATOR
                and account.status == AccountStatus.ACTIVE
            ),
        )
        for account in rows
    ]


async def create_staff(
    session: AsyncSession,
    actor: Account | None,
    data: StaffCreate,
    *,
    bootstrap: bool = False,
) -> Account:
    """Create a moderator or administrator; ``actor`` is None only for the bootstrap."""
    if errors := await taken_contacts(session, data.email, data.phone):
        first = errors[0]
        raise StaffError(409, first.type, first.msg, first.loc[-1])

    now = datetime.now(UTC)
    account = Account(
        display_name=data.display_name,
        email=data.email,
        phone=data.phone,
        password_hash=hash_password(data.password),
        role=AccountRole(data.role),
        status=AccountStatus.ACTIVE,
        # The administrator vouches for these contacts; password resets need the email.
        email_verified=True,
        phone_verified=True,
        created_at=now,
        deactivated_at=None,
    )
    session.add(account)
    await session.flush()
    account.created_at = now
    audit.record(
        session,
        actor or account,
        BOOTSTRAPPED if bootstrap else CREATED,
        TARGET,
        str(account.id),
        {"old": None, "new": _state(account)},
        at=now,
    )
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        if errors := await taken_contacts(session, data.email, data.phone):
            first = errors[0]
            raise StaffError(409, first.type, first.msg, first.loc[-1]) from None
        raise _conflict(
            "email", "staff_conflict", "Another account changed meanwhile. Try again."
        ) from None
    await session.refresh(account)
    return account


async def deactivate_staff(session: AsyncSession, actor: Account, account_id: uuid.UUID) -> Account:
    """FR-111, FR-112: deactivate a staff account, unless it is the last active administrator."""
    await _lock_active_administrators(session)
    account = await _get_staff(session, account_id, lock=True)

    if account.status == AccountStatus.BANNED:
        raise _conflict(
            "status",
            "staff_banned",
            "A banned staff account cannot be deactivated. It is already blocked.",
        )
    if account.deactivated_at is not None:
        raise _conflict(
            "status",
            "staff_already_deactivated",
            "This staff account is already deactivated.",
        )
    if account.status != AccountStatus.ACTIVE:
        raise _conflict(
            "status",
            "staff_suspended",
            "This account is suspended by moderation, not deactivated as staff.",
        )
    if (
        account.role == AccountRole.ADMINISTRATOR
        and await _active_administrator_count(session) <= 1
    ):
        raise _conflict(
            "status",
            "last_active_administrator",
            "The last active administrator cannot be deactivated. "
            "Create or reactivate another administrator first.",
        )

    now = datetime.now(UTC)
    account.status = AccountStatus.SUSPENDED
    account.deactivated_at = now
    # Sign-in is blocked by the status; revoking refresh tokens also ends current sessions.
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.account_id == account.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    audit.record(
        session,
        actor,
        DEACTIVATED,
        TARGET,
        str(account.id),
        {"old": _state(account) | {"status": "active"}, "new": _state(account)},
        at=now,
    )
    await session.commit()
    await session.refresh(account)
    return account


async def reactivate_staff(session: AsyncSession, actor: Account, account_id: uuid.UUID) -> Account:
    """FR-111: return a deactivated staff account to active sign-in."""
    account = await _get_staff(session, account_id, lock=True)

    if account.deactivated_at is None:
        if account.status == AccountStatus.ACTIVE:
            raise _conflict(
                "status", "staff_already_active", "This staff account is already active."
            )
        if account.status == AccountStatus.BANNED:
            raise _conflict(
                "status",
                "staff_banned",
                "A banned account cannot be reactivated through staff management.",
            )
        raise _conflict(
            "status",
            "staff_suspended",
            "This account was suspended by moderation, not deactivated as staff.",
        )

    now = datetime.now(UTC)
    old = _state(account)
    account.status = AccountStatus.ACTIVE
    account.deactivated_at = None
    audit.record(
        session,
        actor,
        REACTIVATED,
        TARGET,
        str(account.id),
        {"old": old, "new": _state(account)},
        at=now,
    )
    await session.commit()
    await session.refresh(account)
    return account


async def request_password_reset(
    session: AsyncSession, actor: Account, account_id: uuid.UUID
) -> tuple[Account, str]:
    """FR-111: issue a fresh reset link for an active staff account.

    The link is emailed by the caller. Issuing a new one invalidates every unused link for
    the account, so only the newest email works.
    """
    account = await _get_staff(session, account_id, lock=True)
    if account.status != AccountStatus.ACTIVE:
        raise _conflict(
            "status",
            "staff_not_active",
            "Reactivate the staff account before sending a password reset link.",
        )

    settings = get_settings()
    now = datetime.now(UTC)
    await session.execute(
        update(PasswordResetToken)
        .where(
            PasswordResetToken.account_id == account.id,
            PasswordResetToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    token = new_token()
    session.add(
        PasswordResetToken(
            account_id=account.id,
            token_hash=hash_token(token),
            expires_at=now + timedelta(minutes=settings.password_reset_minutes),
            created_at=now,
        )
    )
    audit.record(
        session,
        actor,
        PASSWORD_RESET,
        TARGET,
        str(account.id),
        {"old": None, "new": _state(account) | {"delivery": "email"}},
        at=now,
    )
    await session.commit()
    return account, token


async def staff_changes(session: AsyncSession, limit: int = 50) -> list[AuditEntry]:
    """FR-116: the latest staff-account actions, newest first."""
    entries = await session.scalars(
        select(AuditEntry)
        .where(AuditEntry.action.in_(STAFF_ACTIONS))
        .order_by(AuditEntry.created_at.desc())
        .limit(limit)
    )
    return list(entries)


async def bootstrap_administrator(session: AsyncSession, data: StaffCreate) -> Account:
    """FR-109: create the first administrator on a deployment with no active one."""
    if data.role != "administrator":
        raise StaffError(
            422, "bootstrap_administrator_only", "The bootstrap creates an administrator only."
        )
    if await _active_administrator_count(session) > 0:
        raise StaffError(
            409,
            "administrator_exists",
            "An active administrator already exists. Sign in as one to create staff accounts.",
        )
    return await create_staff(session, None, data, bootstrap=True)
