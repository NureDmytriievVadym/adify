"""FR-045 (ADY-024): either participant proposes a new price; the other accepts or declines.

One proposal waits for an answer at a time, and the proposer can withdraw it. Accepting
changes the agreed price and moves the money through Mono first:

- before the initial payment, the customer simply pays the new price; an open payment page
  for the old amount is invalidated;
- a higher price on a paid order asks only for the difference: the order goes to awaiting
  payment with the state to return to recorded (FR-045);
- a lower price on held funds changes nothing at Mono now; Start work finalizes the holds
  for the new price and releases the rest;
- a lower price after the funds were charged is refunded in part at once, recorded as an
  ADY-029 refund like every other return of money.

The price cannot change while the order is disputed (FR-051) or after it ended. A proposal
nobody answered is closed when the order ends.

ADY-060 (FR-128): a proposal notifies the other participant, and accepting or declining it
notifies the proposer, in the app, by email, and by Android push. Withdrawing notifies
nobody: the other participant had not acted on it yet.
"""

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.notifications import events
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order, PriceChange, PriceChangeStatus
from adify_api.orders.state_machine import (
    OrderAction,
    check_transition,
    price_change_outcome,
)
from adify_api.payments import refunds
from adify_api.payments.models import OPEN_PAYMENT_STATUSES, PaymentStatus, RefundReason
from adify_api.payments.mono import MonoClient, MonoError

logger = logging.getLogger(__name__)


def pending_price_change(order: Order) -> PriceChange | None:
    return next((c for c in order.price_changes if c.status == PriceChangeStatus.PENDING), None)


def close_pending_price_change(order: Order, now: datetime) -> None:
    """An order that ended takes no more price changes; an unanswered one is closed."""
    if pending := pending_price_change(order):
        pending.status = PriceChangeStatus.CLOSED
        pending.answered_at = now


def _find(order: Order, change_id: uuid.UUID) -> PriceChange:
    change = next((c for c in order.price_changes if c.id == change_id), None)
    if change is None:
        raise OrderError(404, "price_change_not_found", "This price change does not exist.")
    if change.status != PriceChangeStatus.PENDING:
        raise OrderError(409, "price_change_answered", "This price change is already closed.")
    return change


async def _lock(session: AsyncSession, order: Order, action: OrderAction, account: Account) -> None:
    # Both participants act on the same order; the row lock serializes their clicks.
    await session.refresh(order, with_for_update=True)
    check_transition(order, action, account)


async def propose_price_change(
    session: AsyncSession, order: Order, account: Account, new_price: Decimal
) -> Order:
    """Either participant proposes a new agreed price for the other to answer."""
    await _lock(session, order, OrderAction.PROPOSE_PRICE, account)
    new_price = new_price.quantize(Decimal("0.01"))
    if pending_price_change(order):
        raise OrderError(
            409,
            "price_change_pending",
            "A price change is already waiting for an answer. It must be answered or "
            "withdrawn first.",
        )
    if new_price == order.price:
        raise OrderError(422, "price_unchanged", "Propose a price different from the agreed one.")
    change = PriceChange(
        old_price=order.price,
        new_price=new_price,
        status=PriceChangeStatus.PENDING,
        proposed_by=account,
        proposed_at=datetime.now(UTC),
    )
    order.price_changes.append(change)
    await session.commit()
    await events.price_change_proposed(session, order=order, change=change)
    return order


async def _refund(
    session: AsyncSession, order: Order, amount: Decimal, mono: MonoClient
) -> Decimal:
    """Refund ``amount`` of the charges, newest first, each part recorded as an ADY-029
    refund (``charge_refund``, reason ``price_change``); returns what was asked of Mono.

    Raises ``MonoError`` after recording every refund Mono already accepted.
    """
    remaining = amount
    charges = await refunds.order_payments(session, order, [PaymentStatus.SUCCESS])
    for payment in charges:
        part = min(refunds.refundable(order, payment), remaining)
        if part <= 0:
            continue
        await refunds.return_payment(order, payment, mono, RefundReason.PRICE_CHANGE, part)
        remaining -= part
        if remaining <= 0:
            break
    return amount - remaining


async def accept_price_change(
    session: AsyncSession,
    order: Order,
    account: Account,
    change_id: uuid.UUID,
    mono: MonoClient | None,
) -> Order:
    """The participant who did not propose the price accepts it (FR-045).

    Mono acts first, so a failure there leaves the price and the order unchanged.
    """
    await _lock(session, order, OrderAction.ACCEPT_PRICE, account)
    change = _find(order, change_id)
    if change.proposed_by_id == account.id:
        raise OrderError(
            403,
            "own_price_change",
            "The other participant must accept your proposal; you can withdraw it.",
        )
    secured = await refunds.secured_amount(session, order)
    outcome = price_change_outcome(order, change.new_price, secured)

    open_payments = await refunds.order_payments(session, order, OPEN_PAYMENT_STATUSES)
    if any(p.status == PaymentStatus.PROCESSING for p in open_payments):
        raise OrderError(
            409,
            "payment_in_progress",
            "Mono is processing a payment for this order. Try again when it finishes.",
        )
    refunded = Decimal("0")
    if open_payments or outcome.refund > 0:
        if mono is None:
            raise OrderError(
                503,
                "payments_unavailable",
                "Payments are not available right now. Try again later.",
            )
        try:
            # The payment page for the old amount must not take money any more.
            for payment in open_payments:
                await mono.remove_invoice(payment.invoice_id)
                payment.status = PaymentStatus.EXPIRED
                payment.failure_reason = "Replaced after a price change"
            if outcome.refund > 0:
                refunded = await _refund(session, order, outcome.refund, mono)
        except MonoError as error:
            await session.commit()  # keep what Mono already did; the price is unchanged
            logger.error("Mono failed while changing the price of order %s: %s", order.id, error)
            raise OrderError(
                502,
                "payment_provider_error",
                "Mono could not process the price change. Try again.",
            ) from None

    now = datetime.now(UTC)
    change.status = PriceChangeStatus.ACCEPTED
    change.answered_by = account
    change.answered_at = now
    change.old_price = order.price
    change.amount_due = outcome.additional_amount_due
    change.refunded_amount = refunded or None
    order.price = change.new_price
    order.status = outcome.status
    order.payment_context = outcome.payment_context
    order.payment_return_status = outcome.payment_return_status
    order.additional_amount_due = outcome.additional_amount_due
    await session.commit()
    await events.price_change_accepted(session, order=order, change=change)
    return order


async def decline_price_change(
    session: AsyncSession, order: Order, account: Account, change_id: uuid.UUID
) -> Order:
    """The other participant declines; the agreed price stays."""
    await _lock(session, order, OrderAction.CLOSE_PRICE, account)
    change = _find(order, change_id)
    if change.proposed_by_id == account.id:
        raise OrderError(
            403,
            "own_price_change",
            "You cannot decline your own proposal; withdraw it instead.",
        )
    change.status = PriceChangeStatus.DECLINED
    change.answered_by = account
    change.answered_at = datetime.now(UTC)
    await session.commit()
    await events.price_change_declined(session, order=order, change=change)
    return order


async def withdraw_price_change(
    session: AsyncSession, order: Order, account: Account, change_id: uuid.UUID
) -> Order:
    """The proposer takes the proposal back before it is answered."""
    await _lock(session, order, OrderAction.CLOSE_PRICE, account)
    change = _find(order, change_id)
    if change.proposed_by_id != account.id:
        raise OrderError(
            403,
            "not_price_change_proposer",
            "Only the participant who proposed the price can withdraw it.",
        )
    change.status = PriceChangeStatus.WITHDRAWN
    change.answered_by = account
    change.answered_at = datetime.now(UTC)
    await session.commit()
    return order
