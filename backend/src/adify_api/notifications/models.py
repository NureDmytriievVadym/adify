import uuid
from datetime import UTC, datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class NotificationKind(StrEnum):
    """COM-003 events. Stored as text so later stories add kinds without a migration."""

    LISTINGS_EXPIRED = "listings_expired"
    DISPUTE_OPENED = "dispute_opened"
    # ADY-032: a moderator asked for more evidence, or decided the dispute.
    DISPUTE_EVIDENCE_REQUESTED = "dispute_evidence_requested"
    DISPUTE_RESOLVED = "dispute_resolved"
    # ADY-060: the counter-evidence period ends within 24 hours.
    DISPUTE_EVIDENCE_REMINDER = "dispute_evidence_reminder"
    REPORT_RESOLVED = "report_resolved"
    REPORT_DISMISSED = "report_dismissed"


class EmailStatus(StrEnum):
    PENDING = "pending"
    SENT = "sent"
    # Will be tried again at ``next_email_at``.
    FAILED = "failed"
    # Every attempt failed; the in-app notification stays.
    GIVEN_UP = "given_up"


class Notification(Base):
    """One in-app notification and the email sent for it (COM-003).

    The row is the record that the recipient was notified; the email columns say whether
    the copy by email arrived. The MVP has no read or unread state.
    """

    __tablename__ = "notifications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    # A path in the web app, such as ``/orders/<id>``; emails turn it into a full link.
    link: Mapped[str | None] = mapped_column(String(500))
    # Set here, to the microsecond, so notifications created in one request keep their order.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        server_default=func.now(),
        index=True,
    )
    email_status: Mapped[str] = mapped_column(String(20), default=EmailStatus.PENDING)
    email_attempts: Mapped[int] = mapped_column(Integer, default=0)
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_email_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    email_error: Mapped[str | None] = mapped_column(String(500))


class PushDevice(Base):
    """ADY-060 (FR-128, SW-008): an Android install that receives push notifications.

    The token is the Firebase Cloud Messaging registration token of one app install. A token
    belongs to one account at a time: signing in as someone else on the same phone moves it.
    FCM answering that the token is no longer valid deletes the row.
    """

    __tablename__ = "push_devices"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    # FCM tokens are about 160 characters today; Google documents no maximum.
    token: Mapped[str] = mapped_column(String(4096), unique=True)
    platform: Mapped[str] = mapped_column(String(20), default="android")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )
    # Every registration refreshes it, so stale installs can be told apart later.
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )
