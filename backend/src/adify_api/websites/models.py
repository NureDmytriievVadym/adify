import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class WebsiteStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"


class ConnectedWebsite(Base):
    """A website domain a user connects and verifies with a DNS TXT token (FR-106, SW-007).

    Verified means the user controls the domain's DNS and nothing more (FR-107).
    """

    __tablename__ = "connected_websites"
    __table_args__ = (UniqueConstraint("account_id", "domain", name="uq_connected_website_domain"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    # Lower-case ASCII (IDNA) host name without a trailing dot.
    domain: Mapped[str] = mapped_column(String(253))
    token: Mapped[str] = mapped_column(String(64), unique=True)
    token_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(20), default=WebsiteStatus.PENDING)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_check_result: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
