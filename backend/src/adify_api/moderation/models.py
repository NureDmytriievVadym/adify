import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.accounts.models import _enum
from adify_api.core.db import Base


class ReportTarget(StrEnum):
    LISTING = "listing"
    MESSAGE = "message"
    REVIEW = "review"
    ACCOUNT = "account"


class ReportReason(StrEnum):
    FRAUD = "fraud"
    ILLEGAL_CONTENT = "illegal_content"
    SPAM = "spam"
    HARASSMENT = "harassment"
    OTHER = "other"


class ReportStatus(StrEnum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class ModerationReport(Base):
    __tablename__ = "moderation_reports"
    __table_args__ = (
        Index("ix_moderation_reports_status_created_at", "status", "created_at"),
        Index("ix_moderation_reports_target", "target_type", "target_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    target_type: Mapped[ReportTarget] = mapped_column(_enum(ReportTarget, "report_target"))
    # Target UUIDs are retained even if the reported content is later deleted.
    target_id: Mapped[uuid.UUID] = mapped_column()
    target_owner_id: Mapped[uuid.UUID | None] = mapped_column()
    target_text: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[ReportReason] = mapped_column(_enum(ReportReason, "report_reason"))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default="open")
    dismissal_reason: Mapped[str | None] = mapped_column(Text)
    resolution_details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
