import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class ProhibitedWord(Base):
    """FR-121: a word or phrase that listings and creatives must not contain.

    Stored normalized (NFKC, case-folded, single spaces), so the list has no duplicates that
    differ only in case. Who added or removed it, and when, is in the audit log.
    """

    __tablename__ = "prohibited_words"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    word: Mapped[str] = mapped_column(String(60), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ProhibitedCharacter(Base):
    """FR-122: a character, often an invisible one, that creatives and listings must not
    contain. Kept as its code point, which also works for characters PostgreSQL text cannot
    hold, such as U+0000."""

    __tablename__ = "prohibited_characters"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    code_point: Mapped[int] = mapped_column(Integer, unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    @property
    def character(self) -> str:
        return chr(self.code_point)
