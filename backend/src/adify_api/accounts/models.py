import uuid
from datetime import UTC, datetime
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
    # FR-093: where a provider's payouts go, a checked Ukrainian IBAN without spaces.
    payout_iban: Mapped[str | None] = mapped_column(String(34))
    # FR-067 (ADY-038): when a moderation suspension ends. Empty for a ban and for a staff
    # deactivation, neither of which ends by itself.
    suspended_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def suspension_served(self, now: datetime) -> bool:
        """A moderation suspension whose time is up; the account is active again."""
        if self.status != AccountStatus.SUSPENDED or self.suspended_until is None:
            return False
        until = self.suspended_until
        # SQLite, used by the tests, returns naive datetimes; every stored time is UTC.
        return (until if until.tzinfo else until.replace(tzinfo=UTC)) <= now

    def end_served_suspension(self, now: datetime) -> bool:
        """Lift a suspension whose time is up; true if the account was restored."""
        if not self.suspension_served(now):
            return False
        self.status = AccountStatus.ACTIVE
        self.suspended_until = None
        return True


class AccountBan(Base):
    """FR-068: a permanent ban keyed to the contacts the account had when it was banned."""

    __tablename__ = "account_bans"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    phone: Mapped[str] = mapped_column(String(13), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
