"""ADY-027: FR-053 order state machine — every allowed and forbidden transition."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from adify_api.accounts.models import Account, AccountRole
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order, OrderStatus, PaymentContext
from adify_api.orders.state_machine import (
    PRICE_CHANGEABLE,
    TRANSITIONS,
    ActorRole,
    OrderAction,
    PriceOutcome,
    check_transition,
    has_outstanding_additional_payment,
    price_change_outcome,
    review_deadline,
)
from adify_api.platform_settings.service import DEFAULTS

CUSTOMER_ID = uuid.uuid4()
PROVIDER_ID = uuid.uuid4()
OUTSIDER_ID = uuid.uuid4()


def customer() -> Account:
    return Account(
        id=CUSTOMER_ID,
        display_name="Customer",
        email="customer@example.com",
        phone="+380671111111",
        password_hash="x",
        role=AccountRole.CUSTOMER,
    )


def provider() -> Account:
    return Account(
        id=PROVIDER_ID,
        display_name="Provider",
        email="provider@example.com",
        phone="+380672222222",
        password_hash="x",
        role=AccountRole.PROVIDER,
    )


def staff() -> Account:
    return Account(
        id=uuid.uuid4(),
        display_name="Moderator",
        email="moderator@example.com",
        phone="+380673333333",
        password_hash="x",
        role=AccountRole.MODERATOR,
    )


def outsider() -> Account:
    return Account(
        id=OUTSIDER_ID,
        display_name="Outsider",
        email="outsider@example.com",
        phone="+380674444444",
        password_hash="x",
        role=AccountRole.CUSTOMER,
    )


def order(**values) -> Order:
    fields = {
        "id": uuid.uuid4(),
        "customer_id": CUSTOMER_ID,
        "provider_id": PROVIDER_ID,
        "status": OrderStatus.AWAITING_PAYMENT,
        "payment_context": PaymentContext.INITIAL,
        "payment_return_status": None,
        "additional_amount_due": None,
        "work_started_at": None,
        "review_started_at": None,
        "paid_at": datetime(2026, 12, 1, tzinfo=UTC),
    }
    fields.update(values)
    return Order(**fields)


def actor(action: OrderAction) -> Account | None:
    transition = TRANSITIONS[action]
    if ActorRole.SYSTEM in transition.actors:
        return None
    if ActorRole.STAFF in transition.actors:
        return staff()
    if ActorRole.CUSTOMER in transition.actors and ActorRole.PROVIDER not in transition.actors:
        return customer()
    if ActorRole.PROVIDER in transition.actors and ActorRole.CUSTOMER not in transition.actors:
        return provider()
    return customer()


def error(response: OrderError) -> str:
    return response.type


# The allowed transitions from SRS Appendix A.1, plus the context rules of FR-045/FR-053.
ALLOWED = [
    (OrderStatus.AWAITING_PAYMENT, OrderAction.PAY, OrderStatus.PAID),
    (OrderStatus.AWAITING_PAYMENT, OrderAction.CANCEL, OrderStatus.CANCELED),
    (OrderStatus.AWAITING_PAYMENT, OrderAction.REJECT, OrderStatus.REJECTED),
    (OrderStatus.PAID, OrderAction.START_WORK, OrderStatus.IN_PROGRESS),
    (OrderStatus.PAID, OrderAction.CANCEL, OrderStatus.CANCELED),
    (OrderStatus.PAID, OrderAction.REJECT, OrderStatus.REJECTED),
    (OrderStatus.IN_PROGRESS, OrderAction.SUBMIT_REVIEW, OrderStatus.IN_REVIEW),
    (OrderStatus.IN_PROGRESS, OrderAction.DISPUTE, OrderStatus.DISPUTED),
    (OrderStatus.IN_REVIEW, OrderAction.ACCEPT_WORK, OrderStatus.DONE),
    (OrderStatus.IN_REVIEW, OrderAction.REQUEST_CHANGES, OrderStatus.IN_REVIEW),
    (OrderStatus.IN_REVIEW, OrderAction.AGREE_CHANGES, OrderStatus.IN_PROGRESS),
    (OrderStatus.IN_REVIEW, OrderAction.DECLINE_CHANGES, OrderStatus.IN_REVIEW),
    (OrderStatus.IN_REVIEW, OrderAction.DISPUTE, OrderStatus.DISPUTED),
    (OrderStatus.DISPUTED, OrderAction.RESOLVE_DISPUTE, OrderStatus.DONE),
    (OrderStatus.DISPUTED, OrderAction.REQUEST_EVIDENCE, OrderStatus.DISPUTED),
]


@pytest.mark.parametrize(("status", "action", "target"), ALLOWED)
def test_the_state_machine_allows_each_documented_transition(status, action, target):
    seen = order(status=status)

    assert (
        check_transition(
            seen, action, actor(action), now=datetime(2026, 12, 4, tzinfo=UTC), settings=DEFAULTS
        )
        is target
    )


@pytest.mark.parametrize(
    ("status", "action", "type_"),
    [
        (OrderStatus.AWAITING_PAYMENT, OrderAction.START_WORK, "order_not_paid"),
        (OrderStatus.AWAITING_PAYMENT, OrderAction.SUBMIT_REVIEW, "order_not_in_progress"),
        (OrderStatus.AWAITING_PAYMENT, OrderAction.ACCEPT_WORK, "order_not_in_review"),
        (OrderStatus.PAID, OrderAction.PAY, "order_not_awaiting_payment"),
        (OrderStatus.PAID, OrderAction.SUBMIT_REVIEW, "order_not_in_progress"),
        (OrderStatus.PAID, OrderAction.ACCEPT_WORK, "order_not_in_review"),
        (OrderStatus.IN_PROGRESS, OrderAction.START_WORK, "order_not_paid"),
        (OrderStatus.IN_PROGRESS, OrderAction.ACCEPT_WORK, "order_not_in_review"),
        (OrderStatus.IN_PROGRESS, OrderAction.REQUEST_CHANGES, "order_not_in_review"),
        (OrderStatus.IN_REVIEW, OrderAction.PAY, "order_not_awaiting_payment"),
        (OrderStatus.IN_REVIEW, OrderAction.START_WORK, "order_not_paid"),
        (OrderStatus.IN_REVIEW, OrderAction.SUBMIT_REVIEW, "order_not_in_progress"),
        (OrderStatus.DISPUTED, OrderAction.ACCEPT_WORK, "order_not_in_review"),
        (OrderStatus.DISPUTED, OrderAction.CANCEL, "order_not_endable"),
        (OrderStatus.DONE, OrderAction.CANCEL, "order_not_endable"),
        (OrderStatus.CANCELED, OrderAction.REJECT, "order_not_endable"),
        (OrderStatus.REJECTED, OrderAction.REJECT, "order_not_endable"),
    ],
)
def test_forbidden_state_transitions_are_rejected(status, action, type_):
    with pytest.raises(OrderError) as raised:
        check_transition(
            order(status=status),
            action,
            actor(action),
            now=datetime(2026, 12, 4, tzinfo=UTC),
            settings=DEFAULTS,
        )

    assert raised.value.status_code == 409
    assert error(raised.value) == type_


@pytest.mark.parametrize(
    "action", [a for a in OrderAction if a not in (OrderAction.CANCEL, OrderAction.REJECT)]
)
def test_final_states_accept_no_action(action):
    for status in (OrderStatus.DONE, OrderStatus.CANCELED, OrderStatus.REJECTED):
        with pytest.raises(OrderError) as raised:
            check_transition(
                order(status=status),
                action,
                actor(action),
                now=datetime(2026, 12, 4, tzinfo=UTC),
                settings=DEFAULTS,
            )
        assert raised.value.status_code == 409


@pytest.mark.parametrize(
    ("status", "action", "wrong_actor", "type_"),
    [
        (OrderStatus.AWAITING_PAYMENT, OrderAction.CANCEL, provider(), "not_order_customer"),
        (OrderStatus.AWAITING_PAYMENT, OrderAction.REJECT, customer(), "not_order_provider"),
        (OrderStatus.PAID, OrderAction.START_WORK, customer(), "not_order_provider"),
        (OrderStatus.IN_PROGRESS, OrderAction.SUBMIT_REVIEW, customer(), "not_order_provider"),
        (OrderStatus.IN_REVIEW, OrderAction.ACCEPT_WORK, provider(), "not_order_customer"),
        (OrderStatus.IN_REVIEW, OrderAction.REQUEST_CHANGES, provider(), "not_order_customer"),
        (OrderStatus.IN_REVIEW, OrderAction.AGREE_CHANGES, customer(), "not_order_provider"),
        (OrderStatus.IN_PROGRESS, OrderAction.DISPUTE, outsider(), "not_order_participant"),
        (OrderStatus.DISPUTED, OrderAction.RESOLVE_DISPUTE, customer(), "moderator_required"),
        (OrderStatus.DISPUTED, OrderAction.REQUEST_EVIDENCE, provider(), "moderator_required"),
        (OrderStatus.AWAITING_PAYMENT, OrderAction.PAY, customer(), "not_order_participant"),
        (OrderStatus.PAID, OrderAction.START_TIMEOUT, provider(), "not_order_participant"),
        (OrderStatus.IN_REVIEW, OrderAction.AUTO_COMPLETE, customer(), "not_order_participant"),
    ],
)
def test_the_action_requires_its_role(status, action, wrong_actor, type_):
    with pytest.raises(OrderError) as raised:
        check_transition(
            order(status=status),
            action,
            wrong_actor,
            now=datetime(2026, 12, 4, tzinfo=UTC),
            settings=DEFAULTS,
        )

    assert raised.value.status_code == 403
    assert error(raised.value) == type_


def test_an_outsider_is_not_a_participant():
    with pytest.raises(OrderError) as raised:
        check_transition(
            order(status=OrderStatus.IN_PROGRESS), OrderAction.SUBMIT_REVIEW, outsider()
        )

    assert [raised.value.status_code, error(raised.value)] == [403, "not_order_participant"]


def test_work_start_history_closes_cancellation_and_rejection():
    started = datetime(2026, 12, 1, tzinfo=UTC)
    for status in (OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID):
        for action, who in ((OrderAction.CANCEL, customer()), (OrderAction.REJECT, provider())):
            with pytest.raises(OrderError) as raised:
                check_transition(order(status=status, work_started_at=started), action, who)
            assert [raised.value.status_code, error(raised.value)] == [409, "work_started"]
            assert "Open a dispute" in raised.value.msg


@pytest.mark.parametrize(
    "status",
    [OrderStatus.IN_REVIEW, OrderStatus.DONE, OrderStatus.DISPUTED, OrderStatus.CANCELED],
)
def test_an_order_past_the_work_cannot_be_ended(status):
    started = datetime(2026, 12, 1, tzinfo=UTC)
    for action, who in ((OrderAction.CANCEL, customer()), (OrderAction.REJECT, provider())):
        with pytest.raises(OrderError) as raised:
            check_transition(order(status=status, work_started_at=started), action, who)
        assert [raised.value.status_code, error(raised.value)] == [409, "order_not_endable"]


@pytest.mark.parametrize(
    "return_status", [OrderStatus.PAID, OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW]
)
def test_an_additional_payment_returns_to_the_recorded_state(return_status):
    waiting = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=return_status,
        additional_amount_due=Decimal("500.00"),
    )

    assert check_transition(waiting, OrderAction.PAY) is return_status


def test_the_unpaid_timeout_targets_canceled_for_the_initial_payment():
    assert check_transition(order(), OrderAction.UNPAID_TIMEOUT) is OrderStatus.CANCELED


def test_the_start_timeout_targets_canceled_for_a_paid_order():
    paid = order(status=OrderStatus.PAID)
    assert check_transition(paid, OrderAction.START_TIMEOUT) is OrderStatus.CANCELED


def test_an_additional_payment_needs_a_valid_return_state():
    waiting = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        additional_amount_due=Decimal("500.00"),
    )

    with pytest.raises(OrderError) as raised:
        check_transition(waiting, OrderAction.PAY)

    assert [raised.value.status_code, error(raised.value)] == [409, "payment_return_state_invalid"]


def test_an_additional_payment_is_not_an_unpaid_initial_order():
    waiting = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.PAID,
        additional_amount_due=Decimal("500.00"),
    )

    with pytest.raises(OrderError) as raised:
        check_transition(waiting, OrderAction.UNPAID_TIMEOUT)

    assert error(raised.value) == "additional_payment_timeout"


def test_the_start_timeout_applies_while_an_additional_payment_is_due_before_work():
    waiting = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.PAID,
        additional_amount_due=Decimal("500.00"),
    )

    assert check_transition(waiting, OrderAction.START_TIMEOUT) is OrderStatus.CANCELED


def test_the_start_timeout_does_not_apply_to_an_unpaid_initial_order():
    with pytest.raises(OrderError) as raised:
        check_transition(order(), OrderAction.START_TIMEOUT)

    assert error(raised.value) == "order_not_paid"


def test_the_start_timeout_does_not_apply_after_work_started():
    with pytest.raises(OrderError) as raised:
        check_transition(
            order(
                status=OrderStatus.AWAITING_PAYMENT,
                payment_context=PaymentContext.ADDITIONAL,
                payment_return_status=OrderStatus.IN_PROGRESS,
                work_started_at=datetime(2026, 12, 1, tzinfo=UTC),
            ),
            OrderAction.START_TIMEOUT,
        )

    assert error(raised.value) == "work_started"


def test_an_accepted_unpaid_increase_blocks_done():
    seen = order(
        status=OrderStatus.IN_REVIEW,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_REVIEW,
        additional_amount_due=Decimal("500.00"),
        review_started_at=datetime(2026, 11, 1, tzinfo=UTC),
    )

    assert has_outstanding_additional_payment(seen)
    for action in (OrderAction.ACCEPT_WORK, OrderAction.AUTO_COMPLETE):
        with pytest.raises(OrderError) as raised:
            check_transition(
                seen,
                action,
                actor(action),
                now=datetime(2026, 12, 4, tzinfo=UTC),
                settings=DEFAULTS,
            )
        assert error(raised.value) == "additional_payment_unpaid"


def test_auto_completion_waits_for_the_review_window():
    now = datetime(2026, 12, 4, tzinfo=UTC)
    early = order(status=OrderStatus.IN_REVIEW, review_started_at=now - timedelta(days=13))
    due = order(status=OrderStatus.IN_REVIEW, review_started_at=now - timedelta(days=14))

    with pytest.raises(OrderError) as raised:
        check_transition(early, OrderAction.AUTO_COMPLETE, now=now, settings=DEFAULTS)
    assert error(raised.value) == "review_not_due"
    assert (
        check_transition(due, OrderAction.AUTO_COMPLETE, now=now, settings=DEFAULTS)
        is OrderStatus.DONE
    )
    assert review_deadline(due, DEFAULTS) == due.review_started_at + timedelta(days=14)


def test_disputing_an_order_in_review_uses_the_same_window():
    now = datetime(2026, 12, 4, tzinfo=UTC)
    early = order(status=OrderStatus.IN_REVIEW, review_started_at=now - timedelta(days=13))
    late = order(status=OrderStatus.IN_REVIEW, review_started_at=now - timedelta(days=14))

    assert (
        check_transition(early, OrderAction.DISPUTE, customer(), now=now, settings=DEFAULTS)
        is OrderStatus.DISPUTED
    )
    with pytest.raises(OrderError) as raised:
        check_transition(late, OrderAction.DISPUTE, customer(), now=now, settings=DEFAULTS)
    assert error(raised.value) == "review_window_closed"


def test_a_disputed_order_cannot_be_completed_by_the_timer():
    with pytest.raises(OrderError) as raised:
        check_transition(
            order(status=OrderStatus.DISPUTED),
            OrderAction.AUTO_COMPLETE,
            now=datetime(2026, 12, 4, tzinfo=UTC),
            settings=DEFAULTS,
        )

    assert error(raised.value) == "order_not_in_review"


# ADY-024: price changes (FR-045, FR-051).


@pytest.mark.parametrize("status", sorted(PRICE_CHANGEABLE))
@pytest.mark.parametrize("action", [OrderAction.PROPOSE_PRICE, OrderAction.ACCEPT_PRICE])
def test_either_participant_changes_the_price_of_an_active_order(status, action):
    for account in (customer(), provider()):
        assert check_transition(order(status=status), action, account) is status


@pytest.mark.parametrize("action", [OrderAction.PROPOSE_PRICE, OrderAction.ACCEPT_PRICE])
def test_a_disputed_order_keeps_its_price(action):
    with pytest.raises(OrderError) as raised:
        check_transition(order(status=OrderStatus.DISPUTED), action, customer())

    assert [raised.value.status_code, error(raised.value)] == [409, "order_disputed"]
    assert (
        check_transition(order(status=OrderStatus.DISPUTED), OrderAction.CLOSE_PRICE, provider())
        is OrderStatus.DISPUTED
    )


def test_staff_cannot_change_the_price():
    with pytest.raises(OrderError) as raised:
        check_transition(order(status=OrderStatus.PAID), OrderAction.PROPOSE_PRICE, staff())

    assert error(raised.value) == "not_order_participant"


def test_accepting_work_says_an_increase_is_unpaid():
    seen = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_REVIEW,
        additional_amount_due=Decimal("500.00"),
    )

    with pytest.raises(OrderError) as raised:
        check_transition(seen, OrderAction.ACCEPT_WORK, customer())

    assert error(raised.value) == "additional_payment_unpaid"


def test_before_the_initial_payment_the_new_price_is_simply_due():
    outcome = price_change_outcome(order(), Decimal("3500.00"), Decimal("0"))

    assert outcome == PriceOutcome(
        OrderStatus.AWAITING_PAYMENT, PaymentContext.INITIAL, None, None, Decimal("0")
    )


@pytest.mark.parametrize(
    "status", [OrderStatus.PAID, OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW]
)
def test_a_higher_price_asks_for_the_difference_and_records_the_return_state(status):
    outcome = price_change_outcome(
        order(status=status), Decimal("3500.00"), secured=Decimal("3000.00")
    )

    assert outcome == PriceOutcome(
        OrderStatus.AWAITING_PAYMENT,
        PaymentContext.ADDITIONAL,
        status,
        Decimal("500.00"),
        Decimal("0"),
    )


def test_a_second_increase_keeps_the_recorded_return_state():
    seen = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_PROGRESS,
        additional_amount_due=Decimal("500.00"),
        work_started_at=datetime(2026, 12, 1, tzinfo=UTC),
    )

    outcome = price_change_outcome(seen, Decimal("4000.00"), secured=Decimal("3000.00"))

    assert outcome.payment_return_status is OrderStatus.IN_PROGRESS
    assert outcome.additional_amount_due == Decimal("1000.00")


def test_a_lower_price_on_held_funds_waits_for_start_work():
    outcome = price_change_outcome(
        order(status=OrderStatus.PAID), Decimal("2500.00"), secured=Decimal("3000.00")
    )

    assert outcome == PriceOutcome(
        OrderStatus.PAID, PaymentContext.INITIAL, None, None, Decimal("0")
    )


def test_a_lower_price_after_the_charge_is_refunded():
    seen = order(status=OrderStatus.IN_PROGRESS, work_started_at=datetime(2026, 12, 1, tzinfo=UTC))

    outcome = price_change_outcome(seen, Decimal("2500.00"), secured=Decimal("3000.00"))

    assert outcome.status is OrderStatus.IN_PROGRESS
    assert outcome.refund == Decimal("500.00")


def test_a_price_covered_while_the_difference_is_due_returns_the_order():
    seen = order(
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_REVIEW,
        additional_amount_due=Decimal("500.00"),
        work_started_at=datetime(2026, 12, 1, tzinfo=UTC),
    )

    outcome = price_change_outcome(seen, Decimal("3000.00"), secured=Decimal("3000.00"))

    assert outcome == PriceOutcome(
        OrderStatus.IN_REVIEW, PaymentContext.INITIAL, None, None, Decimal("0")
    )
