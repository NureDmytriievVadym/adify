import uuid

from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import CheckConstraint, ForeignKey, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.chats.service import ChatError
from adify_api.core import malware, storage
from adify_api.core.db import Base

MAX_FILES = 5
MAX_FILE_BYTES = 10 * 1024 * 1024


class ChatAttachment(Base):
    __tablename__ = "chat_message_attachments"
    __table_args__ = (
        CheckConstraint("(payload IS NULL) <> (r2_key IS NULL)", name="one_storage_location"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("chat_messages.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column()
    position: Mapped[int] = mapped_column()
    payload: Mapped[bytes | None] = mapped_column(
        LargeBinary, deferred=True, deferred_raiseload=True
    )
    r2_key: Mapped[str | None] = mapped_column(String(100))


class ChatAttachmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    content_type: str
    size: int


async def prepare_attachments(files: list[UploadFile]) -> list[ChatAttachment]:
    if not files or len(files) > MAX_FILES:
        raise ChatError(422, "attachment_count", f"Attach between 1 and {MAX_FILES} files.")
    attachments: list[ChatAttachment] = []
    for position, file in enumerate(files):
        filename = storage.clean_filename(file.filename or "attachment")
        data = await file.read(MAX_FILE_BYTES + 1)
        if not data:
            raise ChatError(422, "attachment_empty", f"{filename}: this file is empty.")
        if len(data) > MAX_FILE_BYTES:
            raise ChatError(413, "attachment_too_large", f"{filename}: maximum size is 10 MB.")
        try:
            await malware.scan_or_reject(data)
        except malware.InfectedFile:
            raise ChatError(
                422, "malware_detected", f"{filename}: rejected by the malware scan."
            ) from None
        except malware.ScanError:
            raise ChatError(
                503, "malware_scan_unavailable", "The malware scanner is unavailable."
            ) from None
        attachments.append(
            ChatAttachment(
                id=uuid.uuid4(),
                filename=filename,
                content_type=storage.sniff_content_type(data) or "application/octet-stream",
                size=len(data),
                position=position,
                payload=data,
            )
        )
    return attachments
