"""FR-096–FR-098 (ADY-029): money goes back to the card the customer paid with.

Mono returns money only to the original card. A hold is released (nothing was charged, and
when the bank lifts the block is up to the bank); a charge is refunded and reaches the card
in 5–10 business days. Each Mono cancel request is recorded as a :class:`Refund`, pending
until Mono reports it finished, so the order page can show where the money is.

The functions raise ``MonoError`` when Mono refuses; what Mono already did stays recorded in
the session, and the caller decides whether to commit it.
"""

import logging
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.orders.models import Order
from adify_api.payments.models import (
    ACTIVE_REFUND_STATUSES,
    OPEN_PAYMENT_STATUSES,
    Payment,
    PaymentStatus,
    Refund,
    RefundKind,
    RefundReason,
    RefundStatus,
)
from adify_api.payments.mono import MonoClient, MonoError

logger = logging.getLogger(__name__)

# Held, or charged at Start work.
MONEY_AT_MONO = (PaymentStatus.HOLD, PaymentStatus.SUCCESS)
FAILED_REFUND = "Mono could not return the money."


def _aware(moment: datetime | None) -> datetime | None:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def _parse_time(value: Any) -> datetime | None:
    try:
        return _aware(datetime.fromisoformat(value)) if isinstance(value, str) else None
    except ValueError:
        return None


async def order_payments(
    session: AsyncSession, order: Order, statuses: Iterable[PaymentStatus]
) -> list[Payment]:
    return list(
        await session.scalars(
            select(Payment)
            .where(Payment.order_id == order.id, Payment.status.in_(list(statuses)))
            .order_by(Payment.created_at.desc(), Payment.id)
        )
    )


def charged(payment: Payment) -> Decimal:
    """What Mono charged for an invoice: less than its amount when Start work finalized a hold
    for a lower agreed price (ADY-024). Charges from before that column count in full."""
    return payment.amount if payment.charged_amount is None else payment.charged_amount


def refunded(order: Order, payment: Payment) -> Decimal:
    """What is being returned or was returned of this payment; a failed refund returned
    nothing, so the money is still at Mono."""
    return sum(
        (
            r.amount
            for r in order.refunds
            if r.payment_id == payment.id and r.status in ACTIVE_REFUND_STATUSES
        ),
        Decimal("0.00"),
    )


def refundable(order: Order, payment: Payment) -> Decimal:
    """What of a charge Mono can still return. A lower price (ADY-024) refunds a charge in
    part, so a later full refund returns only the rest."""
    return charged(payment) - refunded(order, payment)


def _covered(order: Order, payment: Payment) -> bool:
    """Mono must not return the same money twice: a hold is released once, a charge until
    nothing of it is left."""
    if payment.status == PaymentStatus.SUCCESS:
        return refundable(order, payment) <= 0
    return payment.status == PaymentStatus.HOLD and refunded(order, payment) > 0


async def money_to_return(session: AsyncSession, order: Order) -> list[Payment]:
    """Open invoices to invalidate and held or charged payments not yet fully refunded."""
    return [
        payment
        for payment in await order_payments(
            session, order, [*OPEN_PAYMENT_STATUSES, *MONEY_AT_MONO]
        )
        if not _covered(order, payment)
    ]


async def secured_amount(session: AsyncSession, order: Order) -> Decimal:
    """FR-045 (ADY-024): what the customer has at Mono for this order: holds not being
    released, plus charges less what is being or was refunded."""
    total = Decimal("0.00")
    for payment in await order_payments(session, order, MONEY_AT_MONO):
        if payment.status == PaymentStatus.SUCCESS:
            total += refundable(order, payment)
        elif not _covered(order, payment):
            total += payment.amount
    return total


def _finish(refund: Refund, status: RefundStatus, at: datetime | None, reason: str | None) -> None:
    refund.status = status
    refund.completed_at = at or datetime.now(UTC)
    refund.failure_reason = reason if status == RefundStatus.FAILED else None
    if status == RefundStatus.FAILED:
        logger.error("Refund %s of order %s failed: %s", refund.id, refund.order_id, reason)


async def return_payment(
    order: Order,
    payment: Payment,
    mono: MonoClient,
    reason: RefundReason,
    amount: Decimal | None = None,
) -> Refund:
    """Release one hold, or refund one charge, and record it on the order.

    A charge is refunded by what is left of it, or by ``amount`` for a lower agreed price
    (ADY-024); a hold is always released whole.
    """
    is_charge = payment.status == PaymentStatus.SUCCESS
    left = refundable(order, payment) if is_charge else payment.amount
    amount = min(amount, left) if is_charge and amount is not None else left
    refund = Refund(
        id=uuid.uuid4(),
        order_id=order.id,
        payment_id=payment.id,
        kind=RefundKind.CHARGE_REFUND if is_charge else RefundKind.HOLD_RELEASE,
        status=RefundStatus.PENDING,
        reason=reason,
        amount=amount,
        masked_pan=payment.masked_pan,
        created_at=datetime.now(UTC),
    )
    # ADY-029: a charge is refunded by an amount; a hold is released whole.
    answer = await mono.cancel_invoice(
        payment.invoice_id, amount if is_charge else None, ext_ref=refund.ext_ref
    )
    status = answer.get("status")
    if status == "failure":
        raise MonoError(f"Mono refused to cancel invoice {payment.invoice_id}")
    if status == "success":
        _finish(refund, RefundStatus.SUCCEEDED, None, None)
        # A partial refund leaves the rest of the charge in place (ADY-024).
        if not is_charge or amount >= left:
            payment.status = PaymentStatus.REVERSED
    elif not is_charge:
        # Mono releases a hold at once; the invoice turns reversed when it reports so.
        logger.info("Mono is still releasing the hold of invoice %s", payment.invoice_id)
    order.refunds.append(refund)
    return refund


async def return_funds(
    session: AsyncSession, order: Order, mono: MonoClient, reason: RefundReason
) -> list[Refund]:
    """FR-096–FR-098: leave no money of this order at Mono.

    An unpaid invoice is invalidated, so its payment page can no longer take money; every
    hold is released and every charge refunded in full. More than one payment exists when
    an accepted increase was paid. A payment already refunded is skipped, so a retry after
    a Mono failure returns only what is left.
    """
    refunds = []
    for payment in await money_to_return(session, order):
        if payment.status in OPEN_PAYMENT_STATUSES:
            await mono.remove_invoice(payment.invoice_id)
            payment.status = PaymentStatus.EXPIRED
            payment.failure_reason = "Removed when the order ended"
        else:
            refunds.append(await return_payment(order, payment, mono, reason))
    return refunds


async def refundable_total(session: AsyncSession, order: Order) -> Decimal:
    """What Mono can still refund of the order's charges."""
    return sum(
        (
            refundable(order, payment)
            for payment in await order_payments(session, order, [PaymentStatus.SUCCESS])
        ),
        Decimal("0.00"),
    )


async def refund_part(
    session: AsyncSession, order: Order, mono: MonoClient, amount: Decimal, reason: RefundReason
) -> list[Refund]:
    """ADY-032: return ``amount`` of the order's charges, newest charge first, so a paid price
    increase is refunded before the initial payment. The caller checks that the charges
    cover ``amount``; a hold is never part of it, as a disputed order's money is charged."""
    refunds = []
    for payment in await order_payments(session, order, [PaymentStatus.SUCCESS]):
        if amount <= 0:
            break
        part = min(amount, refundable(order, payment))
        if part <= 0:
            continue
        refunds.append(await return_payment(order, payment, mono, reason, part))
        amount -= part
    return refunds


def apply_refund_updates(order: Order, payment: Payment, data: dict[str, Any]) -> None:
    """Move the payment's pending refunds on from a Mono invoice status or webhook.

    A refund is found in ``cancelList`` by the ``extRef`` sent with it. A ``reversed``
    invoice has returned everything, so its pending refunds succeeded. Finished refunds never
    change, so an out-of-order update cannot undo one.
    """
    masked = (data.get("paymentInfo") or {}).get("maskedPan")
    entries = {
        str(entry.get("extRef")): entry
        for entry in data.get("cancelList") or []
        if isinstance(entry, dict) and entry.get("extRef")
    }
    for refund in order.refunds:
        if refund.payment_id != payment.id:
            continue
        if refund.masked_pan is None and isinstance(masked, str):
            refund.masked_pan = masked[:32]
        if refund.status != RefundStatus.PENDING:
            continue
        entry = entries.get(refund.ext_ref)
        at = _parse_time((entry or data).get("modifiedDate"))
        if entry and entry.get("status") == "failure":
            _finish(refund, RefundStatus.FAILED, at, entry.get("failureReason") or FAILED_REFUND)
        elif (entry and entry.get("status") == "success") or data.get("status") == "reversed":
            _finish(refund, RefundStatus.SUCCEEDED, at, None)
