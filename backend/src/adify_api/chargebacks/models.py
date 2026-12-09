import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account, _enum
from adify_api.core.db import Base


class ChargebackStatus(StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class Chargeback(Base):
    """FR-099 (ADY-033): a cardholder's chargeback that monobank reported for a charged order.

    monobank runs the chargeback process itself; Adify records it so the order's funds stay
    frozen, and its payout blocked, until an administrator marks it resolved. It is separate
    from Adify's own order disputes.
    """

    __tablename__ = "chargebacks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("payments.id"))
    # The charged amount the cardholder disputes.
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[ChargebackStatus] = mapped_column(_enum(ChargebackStatus, "chargeback_status"))
    opened_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[str | None] = mapped_column(String(1000))

    opened_by: Mapped[Account] = relationship(foreign_keys=[opened_by_id], lazy="selectin")
    resolved_by: Mapped[Account | None] = relationship(
        foreign_keys=[resolved_by_id], lazy="selectin"
    )
