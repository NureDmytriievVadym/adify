import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.api.v1.messages import attachment_response
from adify_api.auth.dependencies import Moderator
from adify_api.chats.messages import find_attachment
from adify_api.core.db import get_session
from adify_api.moderation import report_notifications, report_queue, report_workflow
from adify_api.moderation.models import ModerationReport, ReportReason, ReportStatus, ReportTarget
from adify_api.moderation.schemas import ReportedChat, ReportEntry, ReportPage, ReportStatusChange

router = APIRouter(prefix="/moderation/reports", tags=["Moderation"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.get("/queue")
async def reports(
    _actor: Moderator,
    session: SessionDep,
    target_type: ReportTarget | None = None,
    target_id: uuid.UUID | None = None,
    reason: ReportReason | None = None,
    status: ReportStatus | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ReportPage:
    return await report_queue.report_page(
        session,
        target_type=target_type,
        target_id=target_id,
        reason=reason,
        status=status,
        limit=limit,
        offset=offset,
    )


@router.get("/{report_id}")
async def report_details(
    report_id: uuid.UUID, _actor: Moderator, session: SessionDep
) -> ReportEntry:
    report = await report_queue.report_details(session, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="This report could not be found.")
    return report


@router.patch("/{report_id}/status", status_code=204)
async def change_report_status(
    report_id: uuid.UUID, data: ReportStatusChange, actor: Moderator, session: SessionDep
) -> Response:
    if not await report_workflow.change_status(session, actor, report_id, data):
        if await session.get(ModerationReport, report_id) is None:
            raise HTTPException(status_code=404, detail="This report could not be found.")
        raise HTTPException(status_code=409, detail="This report cannot move to that status.")
    if data.status in report_notifications.FINAL_STATUSES:
        await report_notifications.deliver_email(session, report_id)
    return Response(status_code=204)


@router.get("/{report_id}/chat")
async def reported_chat(
    report_id: uuid.UUID, _actor: Moderator, session: SessionDep
) -> ReportedChat:
    match = await report_queue.find_reported_chat(session, report_id)
    if match is None:
        raise HTTPException(status_code=404, detail="This report has no available conversation.")
    chat, message_id = match
    return await report_queue.reported_chat(session, chat, message_id)


@router.get("/{report_id}/chat/attachments/{attachment_id}")
async def reported_chat_attachment(
    report_id: uuid.UUID, attachment_id: uuid.UUID, _actor: Moderator, session: SessionDep
) -> Response:
    match = await report_queue.find_reported_chat(session, report_id)
    if match is None:
        raise HTTPException(status_code=404, detail="This report has no available conversation.")
    chat, _ = match
    attachment = await find_attachment(session, chat.id, attachment_id)
    if attachment is None:
        raise HTTPException(status_code=404, detail="This file could not be found.")
    return attachment_response(attachment)
