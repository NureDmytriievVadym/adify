import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import Date, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.accounts.models import _enum
from adify_api.core.db import Base


class PayoutStatus(StrEnum):
    """Where a provider's payout stands (FR-057, FR-094).

    How the money is actually sent (a Mono split payment or a bank transfer to the IBAN)
    is still to be agreed with monobank (FR-058), so no payout is marked sent yet.
    """

    # The order is done but the provider has not saved a payout IBAN.
    AWAITING_IBAN = "awaiting_iban"
    SCHEDULED = "scheduled"
    # FR-099 (ADY-033): blocked while a monobank chargeback on the order is open.
    FROZEN = "frozen"


class Payout(Base):
    """What a done order pays the provider: the price less the platform fee (FR-057).

    The amounts are copied when the order is done, so later commission changes never
    alter them. A payout not yet sent follows the provider's current IBAN.
    """

    __tablename__ = "payouts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), unique=True
    )
    provider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    platform_fee: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    iban: Mapped[str | None] = mapped_column(String(34))
    status: Mapped[PayoutStatus] = mapped_column(_enum(PayoutStatus, "payout_status"))
    # FR-094: the business day the payout is due, 1–2 business days after the order is done.
    scheduled_for: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
