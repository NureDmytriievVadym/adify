import uuid
from datetime import UTC, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import DateTime, ForeignKey, Index, String, func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column, relationship, selectinload, undefer

from adify_api.chats.attachments import ChatAttachment, ChatAttachmentResponse
from adify_api.chats.models import Chat
from adify_api.core import private_files
from adify_api.core.config import get_settings
from adify_api.core.db import Base


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_messages_chat_id_created_at", "chat_id", "created_at"),
        Index(
            "ix_chat_messages_unread_chat_id",
            "chat_id",
            postgresql_where=text("read_at IS NULL"),
            sqlite_where=text("read_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    chat_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("chats.id", ondelete="CASCADE"))
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    text: Mapped[str] = mapped_column(String(4000))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attachments: Mapped[list[ChatAttachment]] = relationship(
        lazy="raise", order_by=ChatAttachment.position, cascade="all, delete-orphan"
    )


MessageText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=4000, pattern=r"^[^\x00]*$")
]


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[MessageText, Field(min_length=1)]


class MessagesRead(BaseModel):
    message_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]


class UnreadCount(BaseModel):
    count: int
    by_chat: dict[uuid.UUID, int]


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    author_id: uuid.UUID
    text: str
    created_at: datetime
    attachments: list[ChatAttachmentResponse]
    unread: bool = False

    @field_validator("created_at")
    @classmethod
    def utc_if_naive(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


async def list_messages(
    session: AsyncSession, chat_id: uuid.UUID, viewer_id: uuid.UUID | None
) -> list[MessageResponse]:
    messages = await session.scalars(
        select(ChatMessage)
        .where(ChatMessage.chat_id == chat_id)
        .options(selectinload(ChatMessage.attachments))
        .order_by(ChatMessage.created_at, ChatMessage.id)
    )
    result = []
    for message in messages:
        item = MessageResponse.model_validate(message)
        item.unread = (
            viewer_id is not None and message.author_id != viewer_id and message.read_at is None
        )
        result.append(item)
    return result


async def unread_count(session: AsyncSession, viewer_id: uuid.UUID) -> UnreadCount:
    rows = await session.execute(
        select(ChatMessage.chat_id, func.count())
        .join(Chat, Chat.id == ChatMessage.chat_id)
        .where(
            or_(Chat.customer_id == viewer_id, Chat.provider_id == viewer_id),
            ChatMessage.author_id != viewer_id,
            ChatMessage.read_at.is_(None),
        )
        .group_by(ChatMessage.chat_id)
    )
    by_chat = {chat_id: count for chat_id, count in rows}
    return UnreadCount(count=sum(by_chat.values()), by_chat=by_chat)


async def mark_read(
    session: AsyncSession, chat_id: uuid.UUID, viewer_id: uuid.UUID, message_ids: list[uuid.UUID]
) -> None:
    await session.execute(
        update(ChatMessage)
        .where(
            ChatMessage.chat_id == chat_id,
            ChatMessage.id.in_(message_ids),
            ChatMessage.author_id != viewer_id,
            ChatMessage.read_at.is_(None),
        )
        .values(read_at=datetime.now(UTC))
    )
    await session.commit()


async def send_message(
    session: AsyncSession,
    chat_id: uuid.UUID,
    author_id: uuid.UUID,
    text: str,
    attachments: list[ChatAttachment] | None = None,
) -> MessageResponse:
    message = ChatMessage(
        chat_id=chat_id,
        author_id=author_id,
        text=text,
        created_at=datetime.now(UTC),
        attachments=attachments or [],
    )
    saved: list[tuple[uuid.UUID, str | None]] = []
    try:
        if get_settings().r2_bucket:
            for attachment in message.attachments:
                assert attachment.payload is not None
                attachment.r2_key = await private_files.save(
                    attachment.id, attachment.payload, attachment.filename, attachment.content_type
                )
                saved.append((attachment.id, attachment.r2_key))
                attachment.payload = None
        session.add(message)
        await session.flush()
    except Exception:
        await session.rollback()
        await private_files.discard(saved)
        raise
    await session.commit()
    return MessageResponse.model_validate(message)


async def find_attachment(
    session: AsyncSession, chat_id: uuid.UUID, attachment_id: uuid.UUID
) -> ChatAttachment | None:
    return await session.scalar(
        select(ChatAttachment)
        .join(ChatMessage, ChatMessage.id == ChatAttachment.message_id)
        .where(ChatMessage.chat_id == chat_id, ChatAttachment.id == attachment_id)
        .options(undefer(ChatAttachment.payload))
    )
