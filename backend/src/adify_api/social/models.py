import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class SocialAccount(Base):
    """An external account whose ownership the user proved through the platform's OAuth.

    Only the platform's own account id and public name are kept: the access and refresh
    tokens are dropped once the identity is read (FR-105), and no audience or performance
    data is fetched, since the connection proves ownership and nothing more (FR-072).
    """

    __tablename__ = "social_accounts"
    __table_args__ = (
        UniqueConstraint(
            "account_id", "platform", "external_id", name="uq_social_account_external_id"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(255))
    handle: Mapped[str | None] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255))
    profile_url: Mapped[str | None] = mapped_column(String(500))
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set here, to the microsecond, so accounts connected in quick succession keep their order.
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC), server_default=func.now()
    )
