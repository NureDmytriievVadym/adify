import uuid
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountRole
from adify_api.auth.service import AuthError, ensure_active
from adify_api.core.db import get_session
from adify_api.core.security import decode_access_token

bearer = HTTPBearer(auto_error=False)


def auth_error(status_code: int, type_: str, msg: str) -> HTTPException:
    headers = {"WWW-Authenticate": "Bearer"} if status_code == 401 else None
    return HTTPException(
        status_code=status_code,
        detail=[{"loc": ["header", "Authorization"], "msg": msg, "type": type_}],
        headers=headers,
    )


async def get_current_account(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Account:
    if credentials is None:
        raise auth_error(401, "not_authenticated", "Sign in to continue.")
    try:
        account_id = uuid.UUID(str(decode_access_token(credentials.credentials)["sub"]))
    except (jwt.PyJWTError, ValueError):
        raise auth_error(
            401, "invalid_access_token", "Your session has ended. Sign in again."
        ) from None
    return await get_active_account(session, account_id)


async def get_active_account(session: AsyncSession, account_id: uuid.UUID) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise auth_error(401, "invalid_access_token", "Your session has ended. Sign in again.")
    try:
        ensure_active(account)
    except AuthError as error:
        raise auth_error(403, error.type, error.msg) from None
    return account


CurrentAccount = Annotated[Account, Depends(get_current_account)]


def require_participant_account(account: CurrentAccount) -> Account:
    if account.role not in (AccountRole.CUSTOMER, AccountRole.PROVIDER):
        raise auth_error(
            403, "role_not_allowed", "This action requires a customer or provider account."
        )
    return account


ParticipantAccount = Annotated[Account, Depends(require_participant_account)]


def require_moderation(account: CurrentAccount) -> Account:
    if account.role not in (AccountRole.MODERATOR, AccountRole.ADMINISTRATOR):
        raise HTTPException(status_code=403, detail="Moderation access required.")
    return account


Moderator = Annotated[Account, Depends(require_moderation)]


def get_verified_account(account: ParticipantAccount) -> Account:
    """FR-008: phone reveals, chats, listings, and orders need both contacts verified."""
    missing = [
        name
        for name, verified in (
            ("email address", account.email_verified),
            ("phone number", account.phone_verified),
        )
        if not verified
    ]
    if missing:
        raise auth_error(
            403,
            "verification_required",
            f"Verify your {' and '.join(missing)} to continue.",
        )
    return account


VerifiedAccount = Annotated[Account, Depends(get_verified_account)]


def get_administrator(account: CurrentAccount) -> Account:
    """FR-113: platform settings are for administrators only; moderators are refused too."""
    if account.role != AccountRole.ADMINISTRATOR:
        raise auth_error(403, "administrator_required", "Only administrators can do this.")
    return account


AdministratorAccount = Annotated[Account, Depends(get_administrator)]
