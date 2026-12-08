import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import CurrentAccount, ParticipantAccount
from adify_api.core.db import get_session
from adify_api.moderation import report_notifications
from adify_api.notifications import service
from adify_api.notifications.schemas import NotificationResponse

router = APIRouter(prefix="/notifications", tags=["Notifications"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class ReportNotificationResponse(BaseModel):
    report_id: uuid.UUID
    title: str
    message: str
    created_at: datetime
    read_at: datetime | None

    @field_validator("created_at", "read_at")
    @classmethod
    def mark_utc(cls, value: datetime | None) -> datetime | None:
        return value.replace(tzinfo=UTC) if value is not None and value.tzinfo is None else value


class UnreadCount(BaseModel):
    count: int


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


@router.get("/reports")
async def list_report_notifications(
    account: ParticipantAccount,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ReportNotificationResponse]:
    rows = await report_notifications.list_for_reporter(session, account.id, limit, offset)
    result = []
    for notice, report in rows:
        title, message = report_notifications.notification_text(report)
        result.append(
            ReportNotificationResponse(
                report_id=notice.report_id,
                title=title,
                message=message,
                created_at=notice.created_at,
                read_at=notice.read_at,
            )
        )
    return result


@router.get("/unread-count")
async def unread_notifications(account: ParticipantAccount, session: SessionDep) -> UnreadCount:
    return UnreadCount(count=await report_notifications.unread_count(session, account.id))


@router.post("/{report_id}/read", status_code=204)
async def mark_notification_read(
    report_id: uuid.UUID, account: ParticipantAccount, session: SessionDep
) -> Response:
    if not await report_notifications.mark_read(session, account.id, report_id):
        raise HTTPException(status_code=404, detail="This notification could not be found.")
    return Response(status_code=204)
