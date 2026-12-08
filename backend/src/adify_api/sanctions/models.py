import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account, _enum
from adify_api.core.db import Base


class SanctionKind(StrEnum):
    WARNING = "warning"
    SUSPENSION = "suspension"
    BAN = "ban"
    # A suspension or ban lifted early, such as after an appeal.
    REINSTATEMENT = "reinstatement"


class AccountSanction(Base):
    """FR-067, FR-068, FR-104 (ADY-038): one moderation step against an account."""

    __tablename__ = "account_sanctions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[SanctionKind] = mapped_column(_enum(SanctionKind, "sanction_kind"))
    reason: Mapped[str] = mapped_column(Text)
    # When a suspension ends; empty for the other kinds.
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[Account] = relationship(foreign_keys=[created_by_id], lazy="selectin")
