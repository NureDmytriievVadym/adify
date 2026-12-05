import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account
from adify_api.core.db import Base


class AuditEntry(Base):
    """One administrator or moderator action, kept indefinitely (FR-116).

    ADY-053 records platform-setting changes here. Moderation actions and the
    administrator's audit-log page (ADY-039) use the same table.
    """

    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    # A dotted verb such as ``platform_setting.changed``.
    action: Mapped[str] = mapped_column(String(60), index=True)
    target_type: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[str] = mapped_column(String(100))
    # Facts that depend on the action, such as ``{"old": "10.00", "new": "12.00"}``.
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )

    actor: Mapped[Account] = relationship(lazy="selectin")
