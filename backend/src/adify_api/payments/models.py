import uuid
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.accounts.models import _enum
from adify_api.core.db import Base


class PaymentStatus(StrEnum):
    """Mono invoice statuses, stored as Mono reports them."""

    CREATED = "created"
    PROCESSING = "processing"
    HOLD = "hold"
    SUCCESS = "success"
    FAILURE = "failure"
    REVERSED = "reversed"
    EXPIRED = "expired"


# Mono may still change these; the others are final for the invoice.
OPEN_PAYMENT_STATUSES = frozenset({PaymentStatus.CREATED, PaymentStatus.PROCESSING})


class Payment(Base):
    """One Mono invoice for an order (FR-038). A failed or expired invoice stays as history
    and the customer pays again with a new one. An accepted price increase adds an invoice
    for the difference only (FR-045); after work started it is a debit, charged at once."""

    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    invoice_id: Mapped[str] = mapped_column(String(64), unique=True)
    page_url: Mapped[str] = mapped_column(String(500))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[PaymentStatus] = mapped_column(
        _enum(PaymentStatus, "payment_status"), default=PaymentStatus.CREATED
    )
    # FR-039, FR-045 (ADY-024): what Mono charged when the hold was finalized (or the debit
    # paid); it can be less than ``amount`` after an accepted lower price. Null while held.
    # What Mono refunded of it is in ``refunds`` (ADY-029).
    charged_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    failure_reason: Mapped[str | None] = mapped_column(String(500))
    # Mono's modifiedDate of the last applied update; webhooks may arrive out of order.
    provider_modified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # ADY-029: the paying card as Mono masks it (``paymentInfo.maskedPan``), once known.
    # Mono returns money only to this card.
    masked_pan: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RefundKind(StrEnum):
    """How the money goes back (ADY-029)."""

    # Mono canceled a hold: nothing was charged; the bank lifts the block on the card.
    HOLD_RELEASE = "hold_release"
    # Mono returns money it charged at Start work; it reaches the card in 5–10 business days.
    CHARGE_REFUND = "charge_refund"


class RefundStatus(StrEnum):
    # Mono accepted the request and is still processing it.
    PENDING = "pending"
    SUCCEEDED = "succeeded"
    # Mono reported that the money could not be returned.
    FAILED = "failed"


# A payment with one of these refunds is never refunded a second time.
ACTIVE_REFUND_STATUSES = frozenset({RefundStatus.PENDING, RefundStatus.SUCCEEDED})


class RefundReason(StrEnum):
    # FR-096: the order was canceled or rejected before work started, or timed out.
    ORDER_ENDED = "order_ended"
    # A payment Mono confirmed after the order had already ended.
    LATE_PAYMENT = "late_payment"
    # A moderator resolved the order's dispute with a full refund.
    DISPUTE_REFUND = "dispute_refund"
    # ADY-024: a lower agreed price; a charge is refunded in part, or Start work releases a
    # hold the new price no longer needs.
    PRICE_CHANGE = "price_change"


class Refund(Base):
    """FR-096–FR-098 (ADY-029): money returned to the customer's card through Mono.

    One row per Mono cancel request for one payment. The row's id, as hex, is the ``extRef``
    sent to Mono, so the refund's entry in the invoice's ``cancelList`` can be found again.
    """

    __tablename__ = "refunds"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    payment_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("payments.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[RefundKind] = mapped_column(_enum(RefundKind, "refund_kind"))
    status: Mapped[RefundStatus] = mapped_column(
        _enum(RefundStatus, "refund_status"), default=RefundStatus.PENDING
    )
    reason: Mapped[RefundReason] = mapped_column(_enum(RefundReason, "refund_reason"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # The card the money goes back to, copied from the payment.
    masked_pan: Mapped[str | None] = mapped_column(String(32))
    failure_reason: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # When Mono reported the refund finished, either way.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    @property
    def ext_ref(self) -> str:
        return self.id.hex
