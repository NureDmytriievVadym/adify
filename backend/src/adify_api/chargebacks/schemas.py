import uuid
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints

from adify_api.audit.models import AuditEntry
from adify_api.chargebacks.models import Chargeback, ChargebackStatus
from adify_api.orders.models import Order, OrderStatus
from adify_api.payments.models import Payment
from adify_api.payouts.models import PayoutStatus

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]


class ChargebackCreate(BaseModel):
    """What monobank reported, such as the cardholder's reason and monobank's case number."""

    model_config = ConfigDict(extra="forbid")

    reason: Reason


class ChargebackResolve(BaseModel):
    """How monobank closed the chargeback."""

    model_config = ConfigDict(extra="forbid")

    note: Note


class ChargebackOrder(BaseModel):
    id: uuid.UUID
    listing_title: str
    customer: str
    provider: str
    status: OrderStatus
    price_uah: Decimal
    # The payout of a done order; ``None`` until the order is done.
    payout_status: PayoutStatus | None

    @classmethod
    def from_order(cls, order: Order) -> "ChargebackOrder":
        return cls(
            id=order.id,
            listing_title=order.listing.title,
            customer=order.customer.display_name,
            provider=order.provider.display_name,
            status=order.status,
            price_uah=order.price,
            payout_status=order.payout.status if order.payout else None,
        )


class AuditEntryResponse(BaseModel):
    action: str
    actor: str
    details: dict[str, Any]
    created_at: datetime

    @classmethod
    def from_entry(cls, entry: AuditEntry) -> "AuditEntryResponse":
        return cls(
            action=entry.action,
            actor=entry.actor.display_name,
            details=entry.details,
            created_at=entry.created_at,
        )


class ChargebackResponse(BaseModel):
    id: uuid.UUID
    order: ChargebackOrder
    amount_uah: Decimal
    reason: str
    status: ChargebackStatus
    opened_by: str
    opened_at: datetime
    resolved_by: str | None
    resolved_at: datetime | None
    resolution_note: str | None
    # FR-116: the audit entries of this chargeback, oldest first.
    audit: list[AuditEntryResponse]

    @classmethod
    def build(
        cls, chargeback: Chargeback, order: Order, entries: list[AuditEntry]
    ) -> "ChargebackResponse":
        return cls(
            id=chargeback.id,
            order=ChargebackOrder.from_order(order),
            amount_uah=chargeback.amount,
            reason=chargeback.reason,
            status=chargeback.status,
            opened_by=chargeback.opened_by.display_name,
            opened_at=chargeback.opened_at,
            resolved_by=chargeback.resolved_by.display_name if chargeback.resolved_by else None,
            resolved_at=chargeback.resolved_at,
            resolution_note=chargeback.resolution_note,
            audit=[
                AuditEntryResponse.from_entry(e)
                for e in entries
                if e.target_id == str(chargeback.id)
            ],
        )


class ChargeableOrderResponse(ChargebackOrder):
    """A charged order without an open chargeback, and how much Mono charged."""

    charged_uah: Decimal
    work_started_at: datetime | None

    @classmethod
    def build(cls, order: Order, payment: Payment) -> "ChargeableOrderResponse":
        return cls(
            **ChargebackOrder.from_order(order).model_dump(),
            charged_uah=payment.amount,
            work_started_at=order.work_started_at,
        )
