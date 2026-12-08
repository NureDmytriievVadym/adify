"""FR-067, FR-068, FR-104 (ADY-038): account warnings, suspensions, and bans."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountRole
from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth import service as auth
from adify_api.auth.dependencies import CurrentAccount, auth_error
from adify_api.core.db import get_session
from adify_api.sanctions import service
from adify_api.sanctions.schemas import (
    ModeratedAccount,
    ModeratedAccountDetail,
    SanctionCreate,
    SanctionResponse,
    WarningResponse,
)
from adify_api.sanctions.service import SanctionError

router = APIRouter(tags=["Account moderation"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
AccountId = Annotated[uuid.UUID, Path()]


def get_moderation_staff(account: CurrentAccount) -> Account:
    """Moderators and administrators moderate accounts."""
    if account.role not in (AccountRole.MODERATOR, AccountRole.ADMINISTRATOR):
        raise auth_error(
            403, "moderation_required", "Only moderators and administrators can do this."
        )
    return account


ModerationStaff = Annotated[Account, Depends(get_moderation_staff)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {
        "model": ErrorResponse,
        "description": "Not a moderator, or reinstating one's own suspension or ban",
    },
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such account"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "A staff account, or the account is already in that state",
    },
}


def _http_error(error: SanctionError) -> HTTPException:
    return HTTPException(
        status_code=error.status_code,
        detail=[{"loc": ["body"], "msg": error.msg, "type": error.type}],
    )


async def _detail(session: AsyncSession, account: Account) -> ModeratedAccountDetail:
    now = auth.now()
    return ModeratedAccountDetail(
        **ModeratedAccount.from_account(account, now).model_dump(),
        history=[
            SanctionResponse.from_sanction(s) for s in await service.history(session, account.id)
        ],
    )


@router.get("/accounts/me/warnings", response_model=list[WarningResponse])
async def my_warnings(account: CurrentAccount, session: SessionDep) -> list[WarningResponse]:
    """FR-067: the warnings moderators gave this account, the newest first."""
    return [
        WarningResponse(id=w.id, reason=w.reason, created_at=w.created_at)
        for w in await service.warnings_for(session, account)
    ]


@router.get("/moderation/accounts", response_model=list[ModeratedAccount], responses=ERRORS)
async def find_accounts(
    _: ModerationStaff, session: SessionDep, q: Annotated[str, Query(max_length=100)] = ""
) -> list[ModeratedAccount]:
    now = auth.now()
    return [ModeratedAccount.from_account(a, now) for a in await service.find_accounts(session, q)]


@router.get(
    "/moderation/accounts/{account_id}",
    response_model=ModeratedAccountDetail,
    responses=ERRORS,
)
async def get_account(
    account_id: AccountId, _: ModerationStaff, session: SessionDep
) -> ModeratedAccountDetail:
    try:
        account = await service.get_account(session, account_id)
    except SanctionError as error:
        raise _http_error(error) from None
    return await _detail(session, account)


ACTIONS = {
    "warn": service.warn,
    "suspend": service.suspend,
    "ban": service.ban,
    "reinstate": service.reinstate,
}


def _action_route(name: str, summary: str) -> None:
    action = ACTIONS[name]

    @router.post(
        f"/moderation/accounts/{{account_id}}/{name}",
        response_model=ModeratedAccountDetail,
        responses=ERRORS,
        summary=summary,
        name=f"{name}_account",
    )
    async def act(
        account_id: AccountId, body: SanctionCreate, actor: ModerationStaff, session: SessionDep
    ) -> ModeratedAccountDetail:
        try:
            account = await action(session, actor, account_id, body.reason, auth.now())
        except SanctionError as error:
            raise _http_error(error) from None
        return await _detail(session, account)


_action_route("warn", "Warn an account; the warning shows on its account page")
_action_route("suspend", "Suspend an account for the platform's suspension duration")
_action_route("ban", "Ban an account; its email and phone cannot register again")
_action_route("reinstate", "Lift a suspension or ban after an appeal")
