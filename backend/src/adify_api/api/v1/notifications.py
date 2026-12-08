from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import CurrentAccount
from adify_api.core.db import get_session
from adify_api.notifications import service
from adify_api.notifications.schemas import NotificationResponse

router = APIRouter(prefix="/notifications", tags=["Notifications"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get(
    "",
    response_model=list[NotificationResponse],
    responses={401: {"model": ErrorResponse, "description": "Not signed in"}},
)
async def list_notifications(
    account: CurrentAccount, session: SessionDep
) -> list[NotificationResponse]:
    """COM-003: your latest 50 notifications, newest first, each with its email outcome."""
    return [
        NotificationResponse.model_validate(item)
        for item in await service.list_notifications(session, account)
    ]
