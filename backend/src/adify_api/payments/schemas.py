import uuid
from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, field_validator

from adify_api.accounts.models import Account
from adify_api.orders.models import Order
from adify_api.payments.models import (
    OPEN_PAYMENT_STATUSES,
    Payment,
    PaymentStatus,
    Refund,
    RefundKind,
    RefundReason,
    RefundStatus,
)


class PaymentResponse(BaseModel):
    """An order's latest Mono payment. ``page_url`` is only for the customer while it is open."""

    status: PaymentStatus
    amount_uah: Decimal
    page_url: str | None
    failure_reason: str | None
    created_at: datetime

    @classmethod
    def for_viewer(cls, payment: Payment, order: Order, viewer: Account) -> "PaymentResponse":
        payable = viewer.id == order.customer_id and payment.status in OPEN_PAYMENT_STATUSES
        return cls(
            status=payment.status,
            amount_uah=payment.amount,
            page_url=payment.page_url if payable else None,
            failure_reason=payment.failure_reason,
            created_at=payment.created_at,
        )


class RefundResponse(BaseModel):
    """FR-096–FR-098 (ADY-029): money going back to the card the customer paid with.

    ``card`` is the masked card number Mono reported, shown to the customer only; ``null``
    for the provider or while Mono has not reported it.
    """

    id: uuid.UUID
    kind: RefundKind
    status: RefundStatus
    reason: RefundReason
    amount_uah: Decimal
    card: str | None
    failure_reason: str | None
    created_at: datetime
    completed_at: datetime | None

    @field_validator("created_at", "completed_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        # SQLite drops the zone of stored timestamps; every stored time is UTC.
        return value.replace(tzinfo=UTC) if value and value.tzinfo is None else value

    @classmethod
    def for_viewer(cls, refund: Refund, order: Order, viewer: Account) -> "RefundResponse":
        return cls(
            id=refund.id,
            kind=refund.kind,
            status=refund.status,
            reason=refund.reason,
            amount_uah=refund.amount,
            card=refund.masked_pan if viewer.id == order.customer_id else None,
            failure_reason=refund.failure_reason,
            created_at=refund.created_at,
            completed_at=refund.completed_at,
        )
