import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.chargebacks import service
from adify_api.chargebacks.schemas import (
    ChargeableOrderResponse,
    ChargebackCreate,
    ChargebackResolve,
    ChargebackResponse,
)
from adify_api.chargebacks.service import ChargebackError
from adify_api.core.db import get_session
from adify_api.orders.models import Order

router = APIRouter(tags=["Chargebacks"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Not possible now"},
}


def http_error(error: ChargebackError) -> HTTPException:
    detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
    return HTTPException(status_code=error.status_code, detail=detail)


async def _response(session: AsyncSession, chargeback, order: Order) -> ChargebackResponse:
    entries = await service.audit_entries(session, [str(chargeback.id)])
    return ChargebackResponse.build(chargeback, order, entries)


@router.get("/admin/chargebacks", response_model=list[ChargebackResponse], responses=ERRORS)
async def list_chargebacks(
    account: AdministratorAccount, session: SessionDep
) -> list[ChargebackResponse]:
    """FR-099: every recorded chargeback, open first, with its audit entries."""
    rows = await service.list_chargebacks(session)
    entries = await service.audit_entries(session, [str(c.id) for c, _ in rows])
    return [ChargebackResponse.build(c, order, entries) for c, order in rows]


@router.get(
    "/admin/chargebacks/orders", response_model=list[ChargeableOrderResponse], responses=ERRORS
)
async def chargeable_orders(
    account: AdministratorAccount, session: SessionDep
) -> list[ChargeableOrderResponse]:
    """The latest charged orders without an open chargeback."""
    rows = await service.chargeable_orders(session)
    return [ChargeableOrderResponse.build(order, payment) for order, payment in rows]


@router.post(
    "/admin/orders/{order_id}/chargebacks",
    status_code=status.HTTP_201_CREATED,
    response_model=ChargebackResponse,
    responses=ERRORS,
)
async def open_chargeback(
    order_id: uuid.UUID, data: ChargebackCreate, account: AdministratorAccount, session: SessionDep
) -> ChargebackResponse:
    """FR-099: record the chargeback monobank reported; the funds are frozen, the payout
    blocked. Until monobank reports chargebacks automatically, this also simulates one."""
    try:
        chargeback = await service.open_chargeback(
            session, order_id, account, data.reason, datetime.now(UTC)
        )
    except ChargebackError as error:
        raise http_error(error) from None
    return await _response(session, chargeback, await session.get(Order, order_id))


@router.post(
    "/admin/chargebacks/{chargeback_id}/resolve",
    response_model=ChargebackResponse,
    responses=ERRORS,
)
async def resolve_chargeback(
    chargeback_id: uuid.UUID,
    data: ChargebackResolve,
    account: AdministratorAccount,
    session: SessionDep,
) -> ChargebackResponse:
    """FR-099: monobank closed the chargeback; the funds are unfrozen."""
    try:
        chargeback = await service.resolve_chargeback(
            session, chargeback_id, account, data.note, datetime.now(UTC)
        )
    except ChargebackError as error:
        raise http_error(error) from None
    return await _response(session, chargeback, await session.get(Order, chargeback.order_id))
