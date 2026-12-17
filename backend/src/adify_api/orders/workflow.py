"""Order transitions that move money through Mono and the scheduled order timeouts.

Start work charges the hold; canceling and rejecting before work starts release the money
first; the unpaid, review, and start timeouts run from the order job (FR-048–FR-050,
FR-132). Interactive actions raise ``OrderError``; the job skips an order it cannot finish
and retries it on the next run."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.notifications import events
from adify_api.orders.creatives import work_start_blocker
from adify_api.orders.errors import OrderError
from adify_api.orders.models import (
    CancelReason,
    Order,
    OrderStatus,
    PaymentContext,
)
from adify_api.orders.price_changes import close_pending_price_change
from adify_api.orders.review import finish_review
from adify_api.orders.state_machine import OrderAction, check_transition
from adify_api.payments import refunds
from adify_api.payments.models import (
    ACTIVE_REFUND_STATUSES,
    Payment,
    PaymentStatus,
    RefundReason,
)
from adify_api.payments.mono import MonoClient, MonoError
from adify_api.payments.refunds import MONEY_AT_MONO
from adify_api.platform_settings.service import current_settings

logger = logging.getLogger(__name__)

# FR-046, FR-047: an ended order must not receive money.
ENDED_STATUSES = frozenset({OrderStatus.CANCELED, OrderStatus.REJECTED})


def _payments_unavailable() -> OrderError:
    return OrderError(
        503, "payments_unavailable", "Payments are not available right now. Try again later."
    )


async def _release_funds(session: AsyncSession, order: Order, mono: MonoClient) -> None:
    """FR-096: leave nothing at Mono for an order that ends before work starts.

    An unpaid invoice is invalidated and every hold released (a charge left by an
    interrupted Start work is refunded); each release is recorded as a refund the order page
    shows (ADY-029). Raises ``MonoError`` and changes nothing it has not finished when Mono
    refuses.
    """
    await refunds.return_funds(session, order, mono, RefundReason.ORDER_ENDED)


async def start_work(
    session: AsyncSession, order: Order, account: Account, mono: MonoClient | None
) -> Order:
    """FR-039, FR-056: the provider starts a paid order and Mono charges the held funds.

    The order moves to in progress only after Mono finalizes the hold, so a failure at
    Mono leaves it paid and the provider can try again.
    """
    # Two clicks at once must not finalize twice; the second waits and then sees the change.
    await session.refresh(order, with_for_update=True)
    target = check_transition(order, OrderAction.START_WORK, account)
    if blocker := work_start_blocker(order):
        raise OrderError(409, "no_validated_creative", f"{blocker}: the customer must attach one.")
    if mono is None:
        raise _payments_unavailable()
    payments = await refunds.order_payments(session, order, MONEY_AT_MONO)
    if not payments:
        raise OrderError(409, "hold_not_found", "Mono holds no funds for this order.")
    # FR-045 (ADY-024): charge the agreed price and no more. After an accepted lower price
    # the holds are finalized for less, oldest first, and a hold no longer needed is
    # released. A charge left by an interrupted Start work already counts.
    remaining = order.price - sum(
        (refunds.refundable(order, p) for p in payments if p.status == PaymentStatus.SUCCESS),
        Decimal("0"),
    )
    for payment in reversed(payments):
        if payment.status != PaymentStatus.HOLD:
            continue
        amount = min(payment.amount, max(remaining, Decimal("0")))
        try:
            if amount > 0:
                await mono.finalize_hold(payment.invoice_id, amount)
            else:
                # Recorded as a hold release the order page shows (ADY-029).
                await refunds.return_payment(order, payment, mono, RefundReason.PRICE_CHANGE)
        except MonoError as error:
            await session.commit()  # keep what Mono already did; the order stays paid
            logger.error("Finalizing invoice %s failed: %s", payment.invoice_id, error)
            raise OrderError(
                502, "payment_provider_error", "Mono could not charge the payment. Try again."
            ) from None
        if amount > 0:
            payment.status = PaymentStatus.SUCCESS
            payment.charged_amount = amount
            remaining -= amount
    order.status = target
    order.work_started_at = datetime.now(UTC)
    await session.commit()
    await events.to_customer(
        session,
        order,
        "work_started",
        "Work has started on your order",
        f"The provider started work on “{events.title_of(order)}”, and Mono charged the payment. "
        "You will be asked to review the work when it is submitted.",
    )
    return order


async def _end_before_work(
    session: AsyncSession,
    order: Order,
    account: Account,
    mono: MonoClient | None,
    *,
    action: OrderAction,
    reason: CancelReason,
) -> Order:
    await session.refresh(order, with_for_update=True)
    target = check_transition(order, action, account)
    if await refunds.money_to_return(session, order):
        if mono is None:
            raise _payments_unavailable()
        try:
            await _release_funds(session, order, mono)
        except MonoError as error:
            await session.commit()  # keep what Mono already did; the order is unchanged
            logger.error("Releasing the funds of order %s failed: %s", order.id, error)
            raise OrderError(
                502, "payment_provider_error", "Mono could not release the payment. Try again."
            ) from None
    order.status = target
    order.canceled_at = datetime.now(UTC)
    order.cancel_reason = reason
    close_pending_price_change(order, order.canceled_at)
    await session.commit()
    return order


async def cancel_order(
    session: AsyncSession, order: Order, account: Account, mono: MonoClient | None
) -> Order:
    """FR-046 (ADY-025): the customer cancels an order awaiting payment or paid."""
    order = await _end_before_work(
        session,
        order,
        account,
        mono,
        action=OrderAction.CANCEL,
        reason=CancelReason.CUSTOMER_CANCELED,
    )
    await events.to_provider(
        session,
        order,
        "order_canceled",
        "The customer canceled the order",
        f"The customer canceled “{events.title_of(order)}” before work started."
        + (" Mono released the held funds to them." if order.paid_at else ""),
    )
    return order


async def reject_order(
    session: AsyncSession, order: Order, account: Account, mono: MonoClient | None
) -> Order:
    """FR-047 (ADY-026): the provider rejects an order awaiting payment or paid."""
    order = await _end_before_work(
        session,
        order,
        account,
        mono,
        action=OrderAction.REJECT,
        reason=CancelReason.PROVIDER_REJECTED,
    )
    await events.to_customer(
        session,
        order,
        "order_rejected",
        "The provider rejected your order",
        f"The provider rejected “{events.title_of(order)}” before starting work."
        + (" Mono released the held funds back to your card." if order.paid_at else ""),
    )
    return order


async def release_stray_hold(session: AsyncSession, payment: Payment, mono: MonoClient) -> None:
    """A hold that arrives for an order already canceled or rejected is released at once.

    Mono may report a payment made just before its invoice was removed.
    """
    if payment.status != PaymentStatus.HOLD:
        return
    order = await session.get(Order, payment.order_id)
    if order is None or order.status not in ENDED_STATUSES:
        return
    if any(
        r.payment_id == payment.id and r.status in ACTIVE_REFUND_STATUSES for r in order.refunds
    ):
        return
    logger.warning("Order %s ended before its payment arrived; releasing the hold", order.id)
    try:
        await refunds.return_payment(order, payment, mono, RefundReason.LATE_PAYMENT)
    except MonoError as error:
        logger.error("Releasing the stray hold %s failed: %s", payment.invoice_id, error)
        return
    await session.commit()


async def _timeout_cancel(
    session: AsyncSession,
    order: Order,
    mono: MonoClient | None,
    now: datetime,
    *,
    action: OrderAction,
    reason: CancelReason,
) -> Order | None:
    """Apply one scheduled cancellation, or leave the order for the next run."""
    try:
        target = check_transition(order, action)
    except OrderError as error:
        # A participant or a webhook changed the order after the job selected it.
        logger.info("Skipping order %s: %s", order.id, error.msg)
        return None

    if await refunds.money_to_return(session, order):
        if mono is None:
            logger.error("Cannot release order %s: Mono is not configured", order.id)
            return None
        try:
            await _release_funds(session, order, mono)
        except MonoError as error:
            await session.commit()  # keep what Mono already did; the order is unchanged
            logger.error("Releasing the hold of order %s failed: %s", order.id, error)
            return None

    order.status = target
    order.canceled_at = now
    order.cancel_reason = reason
    close_pending_price_change(order, now)
    await session.commit()
    logger.info("Canceled order %s: %s", order.id, reason.value)
    return order


async def cancel_unpaid_orders(
    session: AsyncSession, mono: MonoClient | None, now: datetime | None = None
) -> list[Order]:
    """FR-048: cancel an order whose initial payment is overdue.

    The timeout is the administrator's setting in effect at this run (FR-113). The rule
    never applies to an additional payment; FR-045 still owns that TBD. An open Mono
    invoice is invalidated before the order changes, and a failed release leaves the order
    awaiting payment for the next run.
    """
    now = now or datetime.now(UTC)
    timeout = (await current_settings(session)).unpaid_order_timeout_days
    cutoff = now - timedelta(days=timeout)
    due = await session.scalars(
        select(Order)
        .where(
            Order.status == OrderStatus.AWAITING_PAYMENT,
            Order.payment_context == PaymentContext.INITIAL,
            Order.created_at <= cutoff,
        )
        .order_by(Order.created_at, Order.id)
        .with_for_update()
    )
    canceled = []
    for order in list(due):
        changed = await _timeout_cancel(
            session,
            order,
            mono,
            now,
            action=OrderAction.UNPAID_TIMEOUT,
            reason=CancelReason.UNPAID_TIMEOUT,
        )
        if changed is not None:
            canceled.append(changed)
    return canceled


async def complete_reviewed_orders(
    session: AsyncSession, now: datetime | None = None
) -> list[Order]:
    """FR-049, FR-050: complete an order that sat in review for the full window.

    A disputed order is no longer in review, and an accepted unpaid increase blocks the
    transition, so neither can be completed here. The review timer is the administrator's
    setting in effect at this run (FR-113).
    """
    now = now or datetime.now(UTC)
    settings = await current_settings(session)
    cutoff = now - timedelta(days=settings.review_auto_complete_days)
    due = await session.scalars(
        select(Order)
        .where(
            Order.status == OrderStatus.IN_REVIEW,
            Order.payment_context == PaymentContext.INITIAL,
            Order.review_started_at <= cutoff,
        )
        .order_by(Order.review_started_at, Order.id)
        .with_for_update()
    )
    completed = []
    for order in list(due):
        try:
            target = check_transition(order, OrderAction.AUTO_COMPLETE, now=now, settings=settings)
        except OrderError as error:
            logger.info("Skipping automatic completion of order %s: %s", order.id, error.msg)
            continue
        finish_review(order, target, now)
        await session.commit()
        logger.info("Completed order %s automatically after the review window", order.id)
        completed.append(order)
    return completed


async def cancel_unstarted_orders(
    session: AsyncSession, mono: MonoClient | None, now: datetime | None = None
) -> list[Order]:
    """FR-132: cancel paid orders not started within the timeout and release their holds.

    The timeout counts from the initial hold confirmation and never restarts after a price
    change or additional payment. The timeout is the administrator's setting in effect at
    this run (FR-113). An order whose hold Mono does not release is left in place, logged,
    and retried on the next run; Mono itself cancels a hold after 9 days.

    If a required creative is missing (FR-124), record ``no_validated_creative``.
    """
    now = now or datetime.now(UTC)
    timeout = (await current_settings(session)).paid_order_start_timeout_days
    cutoff = now - timedelta(days=timeout)
    additional_before_work = and_(
        Order.status == OrderStatus.AWAITING_PAYMENT,
        Order.payment_context == PaymentContext.ADDITIONAL,
        Order.work_started_at.is_(None),
    )
    due = await session.scalars(
        select(Order)
        .where(
            or_(Order.status == OrderStatus.PAID, additional_before_work),
            Order.paid_at <= cutoff,
        )
        .order_by(Order.paid_at, Order.id)
        .with_for_update()
    )
    canceled = []
    for order in list(due):
        reason = (
            CancelReason.NO_VALIDATED_CREATIVE
            if work_start_blocker(order)
            else CancelReason.START_TIMEOUT
        )
        changed = await _timeout_cancel(
            session,
            order,
            mono,
            now,
            action=OrderAction.START_TIMEOUT,
            reason=reason,
        )
        if changed is not None:
            canceled.append(changed)
            body = (
                f"“{events.title_of(changed)}” was canceled because work did not start within "
                f"{timeout} days of payment. Mono released the held funds to the customer."
            )
            for send in (events.to_customer, events.to_provider):
                await send(session, changed, "order_timed_out", "The order was canceled", body)
    return canceled
