import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Request,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.api.v1.chats import ERRORS, http_error
from adify_api.api.v1.file_downloads import PRIVATE_HEADERS, signed_download
from adify_api.auth.dependencies import CurrentAccount, VerifiedAccount, require_participant_account
from adify_api.chats import messages
from adify_api.chats.attachments import ChatAttachment, prepare_attachments
from adify_api.chats.messages import MessageCreate, MessageResponse, MessagesRead, MessageText
from adify_api.chats.models import Chat
from adify_api.chats.realtime import notify_chat
from adify_api.chats.service import ChatError, get_chat
from adify_api.core.db import get_session
from adify_api.notifications import events

router = APIRouter(tags=["Chats"], dependencies=[Depends(require_participant_account)])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def require_participant(session: AsyncSession, chat_id: uuid.UUID, account: Account) -> Chat:
    try:
        return await get_chat(session, chat_id, account)
    except ChatError as error:
        raise http_error(error) from None


async def push_message(
    session: AsyncSession, chat: Chat, author: Account, message: MessageResponse
) -> None:
    """ADY-060: after the commit; a push failure is logged and never fails the send."""
    await events.chat_message(
        session,
        chat_id=chat.id,
        participant_ids=[chat.customer_id, chat.provider_id],
        author=author,
        text=message.text,
        has_attachments=bool(message.attachments),
    )


@router.get("/chats/{chat_id}/messages", responses=ERRORS)
async def chat_messages(
    chat_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> list[MessageResponse]:
    await require_participant(session, chat_id, account)
    return await messages.list_messages(session, chat_id, account.id)


@router.post("/chats/{chat_id}/read", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORS)
async def mark_messages_read(
    chat_id: uuid.UUID, data: MessagesRead, account: CurrentAccount, session: SessionDep
) -> Response:
    await require_participant(session, chat_id, account)
    await messages.mark_read(session, chat_id, account.id, data.message_ids)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/chats/{chat_id}/messages", status_code=status.HTTP_201_CREATED, responses=ERRORS)
async def send_message(
    chat_id: uuid.UUID,
    data: MessageCreate,
    account: VerifiedAccount,
    session: SessionDep,
    request: Request,
    background: BackgroundTasks,
) -> MessageResponse:
    chat = await require_participant(session, chat_id, account)
    message = await messages.send_message(session, chat_id, account.id, data.text)
    background.add_task(notify_chat, request.app.state.chat_socket, chat_id)
    await push_message(session, chat, account, message)
    return message


@router.post(
    "/chats/{chat_id}/messages/with-attachments",
    status_code=status.HTTP_201_CREATED,
    responses=ERRORS,
)
async def send_message_with_attachments(
    chat_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    request: Request,
    background: BackgroundTasks,
    files: Annotated[list[UploadFile], File()],
    text: Annotated[MessageText, Form()] = "",
) -> MessageResponse:
    chat = await require_participant(session, chat_id, account)
    try:
        attachments = await prepare_attachments(files)
    except ChatError as error:
        raise http_error(error) from None
    message = await messages.send_message(session, chat_id, account.id, text, attachments)
    background.add_task(notify_chat, request.app.state.chat_socket, chat_id)
    await push_message(session, chat, account, message)
    return message


@router.get("/chats/{chat_id}/attachments/{attachment_id}", responses=ERRORS)
async def download_attachment(
    chat_id: uuid.UUID,
    attachment_id: uuid.UUID,
    account: CurrentAccount,
    session: SessionDep,
) -> Response:
    await require_participant(session, chat_id, account)
    attachment = await messages.find_attachment(session, chat_id, attachment_id)
    if attachment is None:
        raise http_error(ChatError(404, "attachment_not_found", "This file could not be found."))
    return attachment_response(attachment)


def attachment_response(attachment: ChatAttachment) -> Response:
    if attachment.r2_key is not None:
        return signed_download(attachment.r2_key)
    filename = quote(attachment.filename, safe="")
    return Response(
        attachment.payload,
        media_type=attachment.content_type,
        headers={
            **PRIVATE_HEADERS,
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        },
    )
