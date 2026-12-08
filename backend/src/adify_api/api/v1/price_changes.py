"""ADY-024 (FR-045, FR-051): price change proposals on an order."""

import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.accounts.schemas import ErrorResponse
from adify_api.api.v1.orders import ERRORS, http_error
from adify_api.auth.dependencies import VerifiedAccount
from adify_api.core.db import get_session
from adify_api.orders import price_changes, service
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order
from adify_api.orders.schemas import OrderResponse, PriceChangeCreate
from adify_api.payments.mono import MonoClient, get_mono
from adify_api.platform_settings.service import current_settings

router = APIRouter(tags=["Orders"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
MonoDep = Annotated[MonoClient | None, Depends(get_mono)]

PRICE_ERRORS = ERRORS | {
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The order is disputed or ended, a proposal already waits for an answer, "
        "or this one is closed",
    },
    status.HTTP_422_UNPROCESSABLE_CONTENT: {
        "model": ErrorResponse,
        "description": "The price is invalid or unchanged",
    },
}
ACCEPT_ERRORS = PRICE_ERRORS | {
    status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse, "description": "Mono failed"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Payments are not configured",
    },
}


async def _act(
    session: AsyncSession,
    order_id: uuid.UUID,
    account: Account,
    action: Callable[[Order], Awaitable[Order]],
) -> OrderResponse:
    try:
        order = await service.get_order(session, order_id, account)
        order = await action(order)
    except OrderError as error:
        raise http_error(error) from None
    return OrderResponse.for_viewer(order, account, await current_settings(session))


@router.post(
    "/orders/{order_id}/price-changes",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    responses=PRICE_ERRORS,
)
async def propose_price_change(
    order_id: uuid.UUID, data: PriceChangeCreate, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-045: either participant proposes a new agreed price; the other one answers it.

    One proposal waits for an answer at a time. Not while disputed (FR-051) or ended.
    """
    return await _act(
        session,
        order_id,
        account,
        lambda o: price_changes.propose_price_change(session, o, account, data.price_uah),
    )


@router.post(
    "/orders/{order_id}/price-changes/{change_id}/accept",
    response_model=OrderResponse,
    responses=ACCEPT_ERRORS,
)
async def accept_price_change(
    order_id: uuid.UUID,
    change_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    mono: MonoDep,
) -> OrderResponse:
    """FR-045: the other participant accepts; the new price takes effect.

    A higher price on a paid order asks the customer for the difference only and records
    the state to return to. A lower price is finalized at Start work while the funds are
    held, or refunded in part through Mono once they were charged.
    """
    return await _act(
        session,
        order_id,
        account,
        lambda o: price_changes.accept_price_change(session, o, account, change_id, mono),
    )


@router.post(
    "/orders/{order_id}/price-changes/{change_id}/decline",
    response_model=OrderResponse,
    responses=PRICE_ERRORS,
)
async def decline_price_change(
    order_id: uuid.UUID, change_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """The other participant declines; the agreed price stays."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: price_changes.decline_price_change(session, o, account, change_id),
    )


@router.post(
    "/orders/{order_id}/price-changes/{change_id}/withdraw",
    response_model=OrderResponse,
    responses=PRICE_ERRORS,
)
async def withdraw_price_change(
    order_id: uuid.UUID, change_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """The proposer withdraws an unanswered proposal."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: price_changes.withdraw_price_change(session, o, account, change_id),
    )
