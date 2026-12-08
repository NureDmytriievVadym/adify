import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import DateTime, Enum, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class AccountRole(StrEnum):
    CUSTOMER = "customer"
    PROVIDER = "provider"
    MODERATOR = "moderator"
    ADMINISTRATOR = "administrator"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    SUSPENDED = "suspended"
    BANNED = "banned"


def _enum(enum: type[StrEnum], name: str) -> Enum:
    return Enum(
        enum,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=20,
        values_callable=lambda members: [member.value for member in members],
    )


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("public_slug", name="uq_accounts_public_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    display_name: Mapped[str] = mapped_column(String(100))
    public_slug: Mapped[str | None] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    phone: Mapped[str] = mapped_column(String(13), unique=True)
    password_hash: Mapped[str] = mapped_column(String(60))
    role: Mapped[AccountRole] = mapped_column(_enum(AccountRole, "account_role"))
    status: Mapped[AccountStatus] = mapped_column(
        _enum(AccountStatus, "account_status"), default=AccountStatus.ACTIVE
    )
    email_verified: Mapped[bool] = mapped_column(default=False)
    phone_verified: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # FR-022: three months without a successful sign-in expires the owner's listings.
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-111: when an administrator deactivated this staff account. A moderation
    # suspension leaves it empty, so the staff panel never reactivates a suspended user.
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AccountBan(Base):
    """FR-068: a permanent ban keyed to the contacts the account had when it was banned."""

    __tablename__ = "account_bans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str] = mapped_column(String(13), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
