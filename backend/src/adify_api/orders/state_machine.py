"""FR-053: the order state machine.

Every order action goes through :func:`check_transition`. The table below is the SRS
Appendix A.1 table, extended with the role, payment-context, and work-start rules:

- a participant may act only in the role the action belongs to;
- canceling and rejecting are impossible after the first Start work, even when an accepted
  price increase has returned the order to awaiting payment;
- an additional payment returns the order to its recorded state, not to paid;
- an order cannot reach done while an accepted price increase is unpaid;
- a disputed order changes only through a moderator decision;
- the 14-day review window ends the right to dispute and enables automatic completion;
- the price changes only while the order is active and not disputed (FR-045, FR-051), and
  :func:`price_change_outcome` decides where an accepted change leaves the order.

The functions are pure: they raise ``OrderError`` or return the next status. The caller
locks the order, performs any Mono or record side effects, and saves the returned status.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum

from adify_api.accounts.models import Account, AccountRole
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order, OrderStatus, PaymentContext
from adify_api.platform_settings.service import PlatformSettings


class ActorRole(StrEnum):
    CUSTOMER = "customer"
    PROVIDER = "provider"
    STAFF = "staff"
    SYSTEM = "system"


class OrderAction(StrEnum):
    PAY = "pay"
    START_WORK = "start_work"
    SUBMIT_REVIEW = "submit_review"
    ACCEPT_WORK = "accept_work"
    REQUEST_CHANGES = "request_changes"
    AGREE_CHANGES = "agree_changes"
    DECLINE_CHANGES = "decline_changes"
    CANCEL = "cancel"
    REJECT = "reject"
    DISPUTE = "dispute"
    RESOLVE_DISPUTE = "resolve_dispute"
    REQUEST_EVIDENCE = "request_evidence"
    UNPAID_TIMEOUT = "unpaid_timeout"
    START_TIMEOUT = "start_timeout"
    AUTO_COMPLETE = "auto_complete"
    # ADY-024 (FR-045): either participant proposes a price; the other accepts or declines.
    PROPOSE_PRICE = "propose_price"
    ACCEPT_PRICE = "accept_price"
    CLOSE_PRICE = "close_price"


@dataclass(frozen=True)
class Transition:
    """One row of the state machine: who may act, from where, and where the order goes.

    ``target`` is ``None`` for payment confirmation, where the payment context decides
    between ``paid`` and the recorded return state, and for the price-change actions, where
    :func:`price_change_outcome` decides from the money already at Mono.
    """

    action: OrderAction
    sources: frozenset[OrderStatus]
    target: OrderStatus | None
    actors: frozenset[ActorRole]
    state_error: tuple[str, str]
    role_error: tuple[str, str]


def _error(type_: str, msg: str) -> tuple[str, str]:
    return type_, msg


# FR-045: the agreed price can change in any active state except disputed (FR-051).
PRICE_CHANGEABLE = frozenset(
    {
        OrderStatus.AWAITING_PAYMENT,
        OrderStatus.PAID,
        OrderStatus.IN_PROGRESS,
        OrderStatus.IN_REVIEW,
    }
)
PRICE_ACTIONS = frozenset(
    {OrderAction.PROPOSE_PRICE, OrderAction.ACCEPT_PRICE, OrderAction.CLOSE_PRICE}
)


TRANSITIONS: dict[OrderAction, Transition] = {
    OrderAction.PAY: Transition(
        action=OrderAction.PAY,
        sources=frozenset({OrderStatus.AWAITING_PAYMENT}),
        target=None,
        actors=frozenset({ActorRole.SYSTEM}),
        state_error=_error("order_not_awaiting_payment", "This order is not awaiting payment."),
        role_error=_error("not_order_participant", "Only the payment provider confirms a payment."),
    ),
    OrderAction.START_WORK: Transition(
        action=OrderAction.START_WORK,
        sources=frozenset({OrderStatus.PAID}),
        target=OrderStatus.IN_PROGRESS,
        actors=frozenset({ActorRole.PROVIDER}),
        state_error=_error("order_not_paid", "Work can start only on a paid order."),
        role_error=_error("not_order_provider", "Only the provider can start work."),
    ),
    OrderAction.SUBMIT_REVIEW: Transition(
        action=OrderAction.SUBMIT_REVIEW,
        sources=frozenset({OrderStatus.IN_PROGRESS}),
        target=OrderStatus.IN_REVIEW,
        actors=frozenset({ActorRole.PROVIDER}),
        state_error=_error("order_not_in_progress", "Only work in progress can be submitted."),
        role_error=_error("not_order_provider", "Only the provider can submit the work."),
    ),
    OrderAction.ACCEPT_WORK: Transition(
        action=OrderAction.ACCEPT_WORK,
        sources=frozenset({OrderStatus.IN_REVIEW}),
        target=OrderStatus.DONE,
        actors=frozenset({ActorRole.CUSTOMER}),
        state_error=_error("order_not_in_review", "Only submitted work can be accepted."),
        role_error=_error("not_order_customer", "Only the customer can accept the work."),
    ),
    OrderAction.REQUEST_CHANGES: Transition(
        action=OrderAction.REQUEST_CHANGES,
        sources=frozenset({OrderStatus.IN_REVIEW}),
        target=OrderStatus.IN_REVIEW,
        actors=frozenset({ActorRole.CUSTOMER}),
        state_error=_error("order_not_in_review", "Changes can be requested only in review."),
        role_error=_error("not_order_customer", "Only the customer can request changes."),
    ),
    OrderAction.AGREE_CHANGES: Transition(
        action=OrderAction.AGREE_CHANGES,
        sources=frozenset({OrderStatus.IN_REVIEW}),
        target=OrderStatus.IN_PROGRESS,
        actors=frozenset({ActorRole.PROVIDER}),
        state_error=_error("order_not_in_review", "This order is not in review."),
        role_error=_error("not_order_provider", "Only the provider can answer a change request."),
    ),
    OrderAction.DECLINE_CHANGES: Transition(
        action=OrderAction.DECLINE_CHANGES,
        sources=frozenset({OrderStatus.IN_REVIEW}),
        target=OrderStatus.IN_REVIEW,
        actors=frozenset({ActorRole.PROVIDER}),
        state_error=_error("order_not_in_review", "This order is not in review."),
        role_error=_error("not_order_provider", "Only the provider can answer a change request."),
    ),
    OrderAction.CANCEL: Transition(
        action=OrderAction.CANCEL,
        sources=frozenset({OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID}),
        target=OrderStatus.CANCELED,
        actors=frozenset({ActorRole.CUSTOMER}),
        state_error=_error("order_not_endable", "This order can no longer be canceled."),
        role_error=_error("not_order_customer", "Only the customer can cancel an order."),
    ),
    OrderAction.REJECT: Transition(
        action=OrderAction.REJECT,
        sources=frozenset({OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID}),
        target=OrderStatus.REJECTED,
        actors=frozenset({ActorRole.PROVIDER}),
        state_error=_error("order_not_endable", "This order can no longer be rejected."),
        role_error=_error("not_order_provider", "Only the provider can reject an order."),
    ),
    OrderAction.DISPUTE: Transition(
        action=OrderAction.DISPUTE,
        sources=frozenset({OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW}),
        target=OrderStatus.DISPUTED,
        actors=frozenset({ActorRole.CUSTOMER, ActorRole.PROVIDER}),
        state_error=_error(
            "order_not_disputable",
            "Only an order in progress or in review before its review deadline can be disputed.",
        ),
        role_error=_error("not_order_participant", "Only the order participants can dispute it."),
    ),
    OrderAction.RESOLVE_DISPUTE: Transition(
        action=OrderAction.RESOLVE_DISPUTE,
        sources=frozenset({OrderStatus.DISPUTED}),
        target=OrderStatus.DONE,
        actors=frozenset({ActorRole.STAFF}),
        state_error=_error("order_not_disputed", "This order is not disputed."),
        role_error=_error(
            "moderator_required", "Only a moderator or administrator can resolve a dispute."
        ),
    ),
    OrderAction.REQUEST_EVIDENCE: Transition(
        action=OrderAction.REQUEST_EVIDENCE,
        sources=frozenset({OrderStatus.DISPUTED}),
        target=OrderStatus.DISPUTED,
        actors=frozenset({ActorRole.STAFF}),
        state_error=_error("order_not_disputed", "This order is not disputed."),
        role_error=_error(
            "moderator_required", "Only a moderator or administrator can request evidence."
        ),
    ),
    OrderAction.UNPAID_TIMEOUT: Transition(
        action=OrderAction.UNPAID_TIMEOUT,
        sources=frozenset({OrderStatus.AWAITING_PAYMENT}),
        target=OrderStatus.CANCELED,
        actors=frozenset({ActorRole.SYSTEM}),
        state_error=_error("order_not_awaiting_payment", "This order is not awaiting payment."),
        role_error=_error("not_order_participant", "Only the order job can apply a timeout."),
    ),
    OrderAction.START_TIMEOUT: Transition(
        action=OrderAction.START_TIMEOUT,
        sources=frozenset({OrderStatus.PAID, OrderStatus.AWAITING_PAYMENT}),
        target=OrderStatus.CANCELED,
        actors=frozenset({ActorRole.SYSTEM}),
        state_error=_error("order_not_paid", "This order is not waiting for work to start."),
        role_error=_error("not_order_participant", "Only the order job can apply a timeout."),
    ),
    OrderAction.AUTO_COMPLETE: Transition(
        action=OrderAction.AUTO_COMPLETE,
        sources=frozenset({OrderStatus.IN_REVIEW}),
        target=OrderStatus.DONE,
        actors=frozenset({ActorRole.SYSTEM}),
        state_error=_error("order_not_in_review", "Only an order in review can complete."),
        role_error=_error("not_order_participant", "Only the order job can complete an order."),
    ),
    OrderAction.PROPOSE_PRICE: Transition(
        action=OrderAction.PROPOSE_PRICE,
        sources=PRICE_CHANGEABLE,
        target=None,
        actors=frozenset({ActorRole.CUSTOMER, ActorRole.PROVIDER}),
        state_error=_error("order_ended", "The price of an order that has ended cannot change."),
        role_error=_error("not_order_participant", "Only the order participants can do this."),
    ),
    OrderAction.ACCEPT_PRICE: Transition(
        action=OrderAction.ACCEPT_PRICE,
        sources=PRICE_CHANGEABLE,
        target=None,
        actors=frozenset({ActorRole.CUSTOMER, ActorRole.PROVIDER}),
        state_error=_error("order_ended", "The price of an order that has ended cannot change."),
        role_error=_error("not_order_participant", "Only the order participants can do this."),
    ),
    # Declining or withdrawing changes nothing, so it is allowed while disputed too.
    OrderAction.CLOSE_PRICE: Transition(
        action=OrderAction.CLOSE_PRICE,
        sources=PRICE_CHANGEABLE | {OrderStatus.DISPUTED},
        target=None,
        actors=frozenset({ActorRole.CUSTOMER, ActorRole.PROVIDER}),
        state_error=_error("order_ended", "The order has ended, so the proposal is closed."),
        role_error=_error("not_order_participant", "Only the order participants can do this."),
    ),
}


def _aware(moment: datetime | None) -> datetime | None:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def actor_role(order: Order, account: Account | None) -> ActorRole | None:
    """The state-machine role of the actor, or ``None`` for an unrelated account."""
    if account is None:
        return ActorRole.SYSTEM
    if account.id == order.customer_id:
        return ActorRole.CUSTOMER
    if account.id == order.provider_id:
        return ActorRole.PROVIDER
    if account.role in (AccountRole.MODERATOR, AccountRole.ADMINISTRATOR):
        return ActorRole.STAFF
    return None


def has_outstanding_additional_payment(order: Order) -> bool:
    """FR-045: an accepted increase is still unpaid, so the order cannot be done."""
    return order.payment_context == PaymentContext.ADDITIONAL or bool(
        order.additional_amount_due and order.additional_amount_due > 0
    )


def review_deadline(order: Order, settings: PlatformSettings) -> datetime | None:
    """FR-049, FR-052: the end of the 14-day review window, or ``None`` without a start."""
    started = _aware(order.review_started_at)
    return started + timedelta(days=settings.review_auto_complete_days) if started else None


def check_transition(
    order: Order,
    action: OrderAction,
    account: Account | None = None,
    *,
    now: datetime | None = None,
    settings: PlatformSettings | None = None,
) -> OrderStatus:
    """Return the status this action produces, or raise ``OrderError``.

    ``account`` is ``None`` for system actions (payment confirmation and the scheduled
    jobs). ``now`` and ``settings`` are needed for the review-window and auto-completion
    rules; the job and the future dispute action pass them.
    """
    transition = TRANSITIONS[action]
    role = actor_role(order, account)
    if role not in transition.actors:
        # A staff member or an unrelated account is not a participant of this order.
        if role in (None, ActorRole.SYSTEM, ActorRole.STAFF):
            raise OrderError(
                403, "not_order_participant", "Only the order participants can do this."
            )
        type_, msg = transition.role_error
        raise OrderError(403, type_, msg)

    # FR-046, FR-047, FR-053: the first Start work closes cancellation and rejection for
    # good, even if a later price change returns the order to awaiting payment. FIX-005: an
    # order in review, done, disputed, or already ended has nothing left to stop, so only
    # an order still being worked on points to a dispute.
    if (
        action in (OrderAction.CANCEL, OrderAction.REJECT)
        and order.work_started_at is not None
        and order.status in transition.sources | {OrderStatus.IN_PROGRESS}
    ):
        verb = "canceled" if action == OrderAction.CANCEL else "rejected"
        raise OrderError(
            409,
            "work_started",
            f"Work has started, so the order can no longer be {verb}. Open a dispute instead.",
        )

    # FR-051: a disputed order is frozen; only a moderator decides, also about the price.
    if action in (OrderAction.PROPOSE_PRICE, OrderAction.ACCEPT_PRICE):
        if order.status == OrderStatus.DISPUTED:
            raise OrderError(
                409,
                "order_disputed",
                "The price cannot change while the order is disputed; a moderator decides it.",
            )

    # FR-045: while an accepted increase is unpaid the order waits in awaiting payment; say
    # why it cannot be done rather than that it is not in review.
    if action in (OrderAction.ACCEPT_WORK, OrderAction.AUTO_COMPLETE):
        returning = order.status == OrderStatus.AWAITING_PAYMENT and (
            order.payment_return_status in transition.sources
        )
        if returning and has_outstanding_additional_payment(order):
            raise OrderError(
                409,
                "additional_payment_unpaid",
                "The accepted price increase must be paid before the order can be done.",
            )

    if order.status not in transition.sources:
        type_, msg = transition.state_error
        raise OrderError(409, type_, msg)

    if action in PRICE_ACTIONS:
        # The order stays where it is; price_change_outcome decides an accepted change.
        return order.status

    if action == OrderAction.PAY:
        if order.payment_context == PaymentContext.ADDITIONAL:
            target = order.payment_return_status
            if target not in (
                OrderStatus.PAID,
                OrderStatus.IN_PROGRESS,
                OrderStatus.IN_REVIEW,
            ):
                raise OrderError(
                    409,
                    "payment_return_state_invalid",
                    "The order has no valid state to return to after the additional payment.",
                )
            return target
        return OrderStatus.PAID

    if action == OrderAction.UNPAID_TIMEOUT:
        if order.payment_context != PaymentContext.INITIAL:
            raise OrderError(
                409,
                "additional_payment_timeout",
                "The unpaid-order timeout applies only to the initial payment.",
            )
        return OrderStatus.CANCELED

    if action == OrderAction.START_TIMEOUT:
        if order.work_started_at is not None:
            raise OrderError(
                409, "work_started", "Work has started, so the start timeout no longer applies."
            )
        if (
            order.status == OrderStatus.AWAITING_PAYMENT
            and order.payment_context != PaymentContext.ADDITIONAL
        ):
            raise OrderError(
                409,
                "order_not_paid",
                "The start timeout applies only after the initial payment or while an "
                "additional payment is due before work starts.",
            )
        return OrderStatus.CANCELED

    if action in (OrderAction.ACCEPT_WORK, OrderAction.AUTO_COMPLETE):
        if has_outstanding_additional_payment(order):
            raise OrderError(
                409,
                "additional_payment_unpaid",
                "The accepted price increase must be paid before the order can be done.",
            )

    if action == OrderAction.AUTO_COMPLETE:
        if now is None or settings is None:
            raise ValueError("Auto-completion needs the current time and platform settings.")
        deadline = review_deadline(order, settings)
        if deadline is None:
            raise OrderError(
                409, "review_not_started", "The order has no review start time to count from."
            )
        if _aware(now) < deadline:
            raise OrderError(
                409,
                "review_not_due",
                "The 14-day review window has not ended yet.",
            )

    if action == OrderAction.DISPUTE and order.status == OrderStatus.IN_REVIEW:
        if now is not None and settings is not None:
            deadline = review_deadline(order, settings)
            if deadline is not None and _aware(now) >= deadline:
                raise OrderError(
                    409,
                    "review_window_closed",
                    "The review window has ended, so the order can no longer be disputed.",
                )

    if transition.target is None:
        raise ValueError(f"{action} has no fixed target status.")
    return transition.target


@dataclass(frozen=True)
class PriceOutcome:
    """Where an accepted price change leaves the order (FR-045)."""

    status: OrderStatus
    payment_context: PaymentContext
    payment_return_status: OrderStatus | None
    additional_amount_due: Decimal | None
    # What Mono must refund now: only a charge after work started is refunded at once.
    refund: Decimal


def price_change_outcome(order: Order, new_price: Decimal, secured: Decimal) -> PriceOutcome:
    """FR-045: the state after the price becomes ``new_price``.

    ``secured`` is what the customer has at Mono for this order: held, or charged less
    refunds. Before the initial payment nothing is secured and the customer simply pays the
    new price. Otherwise a higher price asks only for the difference and records the state
    to return to; a price covered by the money at Mono returns the order to that state. A
    hold larger than the price is finalized for the price at Start work, while a charge
    larger than the price is refunded in part at once.
    """
    if order.status == OrderStatus.AWAITING_PAYMENT and (
        order.payment_context == PaymentContext.INITIAL
    ):
        return PriceOutcome(
            OrderStatus.AWAITING_PAYMENT, PaymentContext.INITIAL, None, None, Decimal("0")
        )
    underlying = (
        order.payment_return_status
        if order.status == OrderStatus.AWAITING_PAYMENT
        else order.status
    )
    if underlying not in (OrderStatus.PAID, OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW):
        raise OrderError(
            409,
            "payment_return_state_invalid",
            "The order has no valid state to return to after the additional payment.",
        )
    if new_price > secured:
        return PriceOutcome(
            OrderStatus.AWAITING_PAYMENT,
            PaymentContext.ADDITIONAL,
            underlying,
            new_price - secured,
            Decimal("0"),
        )
    refund = secured - new_price if order.work_started_at is not None else Decimal("0")
    return PriceOutcome(underlying, PaymentContext.INITIAL, None, None, refund)
