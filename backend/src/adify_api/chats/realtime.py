import logging
import time
import uuid

import jwt
import socketio
from fastapi import HTTPException
from sqlalchemy.exc import SQLAlchemyError

from adify_api.auth.dependencies import get_active_account, require_participant_account
from adify_api.chats.service import ChatError, get_chat
from adify_api.core.config import Settings
from adify_api.core.db import get_sessionmaker
from adify_api.core.security import decode_access_token

logger = logging.getLogger(__name__)


def create_chat_socket(settings: Settings) -> socketio.AsyncServer:
    server = socketio.AsyncServer(
        async_mode="asgi",
        cors_allowed_origins=settings.cors_origins,
        cors_credentials=False,
        transports=["websocket"],
        max_http_buffer_size=16 * 1024,
    )

    @server.event
    async def connect(sid, environ, auth):
        if not isinstance(auth, dict) or not isinstance(auth.get("token"), str):
            return False
        try:
            claims = decode_access_token(auth["token"])
            chat_id = uuid.UUID(str(auth.get("chat_id")))
            account_id = uuid.UUID(str(claims["sub"]))
            async with get_sessionmaker()() as session:
                account = require_participant_account(await get_active_account(session, account_id))
                await get_chat(session, chat_id, account)
        except (jwt.PyJWTError, ValueError, HTTPException, ChatError):
            return False
        await server.save_session(sid, {"account_id": account_id, "expires_at": int(claims["exp"])})
        await server.enter_room(sid, str(chat_id))

    return server


async def notify_chat(server: socketio.AsyncServer, chat_id: uuid.UUID) -> None:
    """Notify participants after the message commits. The REST API serves the message itself."""
    subscribers = list(server.manager.get_participants("/", str(chat_id)))
    if not subscribers:
        return
    try:
        async with get_sessionmaker()() as session:
            for sid, _ in subscribers:
                try:
                    connection = await server.get_session(sid)
                except KeyError:  # The tab disconnected while the message was being saved.
                    continue
                try:
                    if connection["expires_at"] <= time.time():
                        await server.disconnect(sid)
                        continue
                    account = require_participant_account(
                        await get_active_account(session, connection["account_id"])
                    )
                    await get_chat(session, chat_id, account)
                except (HTTPException, ChatError):
                    await server.disconnect(sid)
                    continue
                await server.emit("chat_changed", to=sid)
    except SQLAlchemyError:
        logger.exception("Could not notify chat %s after saving a message", chat_id)
