import logging
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import (
    AccountResponse,
    ErrorResponse,
    PayoutIbanUpdate,
    RegistrationRequest,
)
from adify_api.accounts.service import RegistrationError, register_account
from adify_api.auth.dependencies import CurrentAccount
from adify_api.core.db import get_session
from adify_api.core.mail import DeliveryError
from adify_api.payouts import service as payouts
from adify_api.verification import service as verification
from adify_api.verification.models import VerificationChannel

router = APIRouter(prefix="/accounts", tags=["Accounts"])
logger = logging.getLogger(__name__)

ERROR_STATUS = {"banned": status.HTTP_403_FORBIDDEN, "taken": status.HTTP_409_CONFLICT}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AccountResponse,
    responses={
        status.HTTP_403_FORBIDDEN: {
            "model": ErrorResponse,
            "description": "Email or phone of a banned account",
        },
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Email or phone already registered",
        },
    },
)
async def register(
    data: RegistrationRequest,
    session: Annotated[AsyncSession, Depends(get_session)],
    background: BackgroundTasks,
) -> AccountResponse | JSONResponse:
    """Register a customer or provider account and email it a verification code."""
    try:
        account = await register_account(session, data)
    except RegistrationError as error:
        body = ErrorResponse(detail=error.errors)
        return JSONResponse(status_code=ERROR_STATUS[error.kind], content=body.model_dump())
    return AccountResponse.model_validate(account)


async def _deliver_welcome_code(account, code: str) -> None:
    # A mail outage must not fail registration; the user can request the code again.
    try:
        await verification.deliver_code(account, VerificationChannel.EMAIL, code)
    except DeliveryError:
        logger.exception("Could not email the verification code to account %s", account.id)


@router.get(
    "/me",
    response_model=AccountResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Suspended or banned"},
    },
)
async def me(account: CurrentAccount) -> AccountResponse:
    """The signed-in account's own profile (FR-009)."""
    return AccountResponse.model_validate(account)


@router.put(
    "/me/payout-iban",
    response_model=AccountResponse,
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
        status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not a provider"},
    },
)
async def set_payout_iban(
    data: PayoutIbanUpdate,
    account: CurrentAccount,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AccountResponse:
    """FR-093: the provider's IBAN for payouts; a payout not yet sent follows it."""
    try:
        account = await payouts.set_payout_iban(session, account, data.iban, datetime.now(UTC))
    except payouts.PayoutError as error:
        detail = [{"loc": ["body", "iban"], "msg": error.msg, "type": error.type}]
        raise HTTPException(status_code=error.status_code, detail=detail) from None
    return AccountResponse.model_validate(account)
