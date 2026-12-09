import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.core.config import get_settings
from adify_api.core.public_ids import compact_uuid
from adify_api.notifications import events
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order, OrderStatus, PaymentContext
from adify_api.orders.state_machine import OrderAction, check_transition
from adify_api.payments.models import OPEN_PAYMENT_STATUSES, Payment, PaymentStatus, RefundStatus
from adify_api.payments.mono import MonoClient, MonoError
from adify_api.payments.refunds import apply_refund_updates, secured_amount
from adify_api.platform_settings.service import current_settings

logger = logging.getLogger(__name__)


class PaymentError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


def _aware(moment: datetime | None) -> datetime | None:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def _parse_time(value: Any) -> datetime | None:
    try:
        return _aware(datetime.fromisoformat(value)) if isinstance(value, str) else None
    except ValueError:
        return None


async def latest_payment(session: AsyncSession, order_id: uuid.UUID) -> Payment | None:
    return await session.scalar(
        select(Payment)
        .where(Payment.order_id == order_id)
        .order_by(Payment.created_at.desc(), Payment.id)
        .limit(1)
    )


async def start_payment(
    session: AsyncSession, order: Order, account: Account, mono: MonoClient | None
) -> Payment:
    """FR-038: the customer pays an order awaiting payment; Mono holds the funds.

    An invoice that is still open is reused, so paying twice opens the same Mono page.
    """
    if account.id != order.customer_id:
        raise PaymentError(403, "not_order_customer", "Only the customer pays for an order.")
    if order.status != OrderStatus.AWAITING_PAYMENT:
        raise PaymentError(409, "order_not_awaiting_payment", "This order is not awaiting payment.")
    if mono is None:
        raise PaymentError(
            503, "payments_unavailable", "Payments are not available right now. Try again later."
        )
    # FR-045: an additional payment is only the accepted difference, never the full price.
    amount = (
        order.additional_amount_due
        if order.payment_context == PaymentContext.ADDITIONAL
        else order.price
    )
    if amount is None or amount <= 0:
        raise PaymentError(
            409,
            "additional_amount_missing",
            "The amount of the additional payment is not recorded on this order.",
        )
    try:
        check_transition(order, OrderAction.PAY)
    except OrderError as error:
        raise PaymentError(error.status_code, error.type, error.msg) from None
    current = await latest_payment(session, order.id)
    if current and current.status in OPEN_PAYMENT_STATUSES and current.amount == amount:
        return current

    settings = get_settings()
    webhook_url = (
        f"{settings.api_public_url.rstrip('/')}/api/v1/payments/mono/webhook"
        if settings.api_public_url
        else None
    )
    try:
        invoice = await mono.create_hold_invoice(
            amount=amount,
            reference=str(order.id),
            destination=f"Adify order: {order.listing.title}"[:280],
            redirect_url=f"{settings.web_base_url}/orders/{compact_uuid(order.id)}?payment=return",
            webhook_url=webhook_url,
            # FR-045: after work started there is no later Start work to finalize a hold, so
            # the difference is charged at once.
            debit=order.work_started_at is not None,
        )
    except MonoError as error:
        logger.error("Mono invoice for order %s failed: %s", order.id, error)
        raise PaymentError(
            502, "payment_provider_error", "Mono could not start the payment. Try again shortly."
        ) from None
    payment = Payment(
        order_id=order.id,
        invoice_id=invoice["invoiceId"],
        page_url=invoice["pageUrl"],
        amount=amount,
        status=PaymentStatus.CREATED,
        created_at=datetime.now(UTC),
    )
    session.add(payment)
    await session.commit()
    return payment


async def apply_invoice_update(session: AsyncSession, data: dict[str, Any]) -> Payment | None:
    """Record a Mono invoice status from a webhook or the status API.

    Mono does not guarantee webhook order, so an update older than the last applied one is
    skipped. ``hold`` moves an order awaiting payment to paid.
    """
    payment = await session.scalar(
        select(Payment).where(Payment.invoice_id == str(data.get("invoiceId")))
    )
    if payment is None:
        return None
    # ADY-029: the card Mono charged, and the progress of refunds, which only move forward.
    masked = (data.get("paymentInfo") or {}).get("maskedPan")
    if isinstance(masked, str) and masked:
        payment.masked_pan = masked[:32]
    order = await session.get(Order, payment.order_id)
    if order is not None:
        apply_refund_updates(order, payment, data)
    modified = _parse_time(data.get("modifiedDate"))
    applied = _aware(payment.provider_modified_at)
    if applied and modified and modified <= applied:
        await session.commit()
        return payment
    try:
        status = PaymentStatus(data.get("status"))
    except ValueError:
        logger.warning("Unknown Mono status %r for %s", data.get("status"), payment.invoice_id)
        await session.commit()
        return payment

    payment.status = status
    payment.failure_reason = data.get("failureReason")
    payment.provider_modified_at = modified
    if status == PaymentStatus.SUCCESS and payment.charged_amount is None:
        # A debit (FR-045, after work started) is charged in full when paid.
        payment.charged_amount = payment.amount
    paid: Order | None = None
    if status in (PaymentStatus.HOLD, PaymentStatus.SUCCESS):
        if order is not None and order.status == OrderStatus.AWAITING_PAYMENT:
            await _apply_payment(session, order)
            # ADY-065: the provider hears once the money is held and the start clock runs.
            if order.status == OrderStatus.PAID:
                paid = order
    await session.commit()
    if paid is not None:
        timeout = (await current_settings(session)).paid_order_start_timeout_days
        await events.order_paid(
            session,
            order=paid,
            listing=events.title_of(paid),
            start_by=paid.paid_at + timedelta(days=timeout),
        )
    return payment


async def _apply_payment(session: AsyncSession, order: Order) -> None:
    """FR-038, FR-045: the initial hold moves the order to paid; an additional payment
    returns it to the state recorded when the increase was accepted.

    What is due is counted from the money at Mono, so a payment made on an invoice for an
    amount that a later price change replaced still counts, and only the rest stays due.
    """
    now = datetime.now(UTC)
    due = order.price - await secured_amount(session, order)
    if due > 0:
        if order.payment_context == PaymentContext.INITIAL:
            order.payment_context = PaymentContext.ADDITIONAL
            order.payment_return_status = OrderStatus.PAID
        if order.paid_at is None:
            order.paid_at = now
        order.additional_amount_due = due
        return
    order.status = check_transition(order, OrderAction.PAY)
    if order.paid_at is None:
        order.paid_at = now
    order.payment_context = PaymentContext.INITIAL
    order.payment_return_status = None
    order.additional_amount_due = None


async def sync_payment(session: AsyncSession, order: Order, mono: MonoClient | None) -> Payment:
    """The order's latest payment, refreshed from Mono's status API while it is open.

    This also covers environments where Mono cannot reach the webhook, such as localhost.
    """
    payment = await latest_payment(session, order.id)
    if payment is None:
        raise PaymentError(404, "payment_not_found", "This order has no payment yet.")
    if payment.status in OPEN_PAYMENT_STATUSES and mono is not None:
        try:
            await apply_invoice_update(session, await mono.invoice_status(payment.invoice_id))
        except MonoError as error:
            logger.warning("Mono status for invoice %s failed: %s", payment.invoice_id, error)
    return payment


async def sync_refunds(session: AsyncSession, order: Order, mono: MonoClient | None) -> None:
    """ADY-029: refresh the order's pending refunds from Mono's status API.

    Covers environments Mono's webhook cannot reach, such as localhost. A Mono failure only
    leaves the refunds pending until the next look.
    """
    pending = {r.payment_id for r in order.refunds if r.status == RefundStatus.PENDING}
    if not pending or mono is None:
        return
    for payment_id in sorted(pending):
        payment = await session.get(Payment, payment_id)
        if payment is None:
            continue
        try:
            await apply_invoice_update(session, await mono.invoice_status(payment.invoice_id))
        except MonoError as error:
            logger.warning("Mono status for invoice %s failed: %s", payment.invoice_id, error)
