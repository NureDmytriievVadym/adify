"""ADY-024: either participant proposes a new price and the other accepts it (FR-045)."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from httpx import AsyncClient
from test_disputes import end_evidence_period
from test_orders import sign_up
from test_payments import FakeMono, error_type, invoice, send_webhook
from test_platform_settings import staff
from test_start_work import create_order, get_order, pay, set_order

from adify_api.accounts.models import AccountRole
from adify_api.core.config import get_settings
from adify_api.orders.workflow import complete_reviewed_orders
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

NOW = datetime.now(UTC)


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path / "files"))
    return tmp_path / "files"


@pytest.fixture
def mono(app) -> FakeMono:
    fake = FakeMono()
    app.dependency_overrides[get_mono] = lambda: fake
    return fake


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def outsider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "outsider@example.com", "+380673333333")


@pytest.fixture
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )


@pytest.fixture
async def awaiting(client, customer, provider) -> str:
    return await create_order(client, customer, provider)


@pytest.fixture
async def paid(client, mono, customer, provider) -> str:
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    return order


@pytest.fixture
async def started(client, mono, provider, paid) -> str:
    assert (await client.post(f"/api/v1/orders/{paid}/start", headers=provider)).is_success
    return paid


def url(order: str) -> str:
    return f"/api/v1/orders/{order}/price-changes"


async def propose(client: AsyncClient, order: str, headers, price: str):
    return await client.post(url(order), json={"price_uah": price}, headers=headers)


async def answer(client: AsyncClient, order: str, headers, verb: str = "accept"):
    """Answers the order's pending proposal (accept, decline, or withdraw)."""
    seen = await get_order(client, order, headers)
    [pending] = [c for c in seen["price_changes"] if c["status"] == "pending"]
    return await client.post(f"{url(order)}/{pending['id']}/{verb}", headers=headers)


async def change_price(client, order: str, proposer, acceptor, price: str) -> dict:
    assert (await propose(client, order, proposer, price)).status_code == 201
    accepted = await answer(client, order, acceptor)
    assert accepted.status_code == 200, accepted.text
    return accepted.json()


async def pay_difference(client, mono: FakeMono, customer, order: str, status: str) -> str:
    started = await client.post(f"/api/v1/orders/{order}/payment", headers=customer)
    assert started.status_code == 201, started.text
    invoice_id = started.json()["page_url"].rsplit("/", 1)[1]
    assert (await send_webhook(client, mono, invoice(invoice_id, status))).status_code == 200
    return invoice_id


# Acceptance 1: before the initial payment the amount due simply follows the price.


async def test_the_provider_proposes_a_price_on_an_unpaid_order(
    client, mono, customer, provider, awaiting
):
    proposed = await propose(client, awaiting, provider, "3500")

    assert proposed.status_code == 201
    order = proposed.json()
    [change] = order["price_changes"]
    assert change["status"] == "pending"
    assert [change["old_price_uah"], change["new_price_uah"]] == ["3000.00", "3500.00"]
    assert change["provider_payout_uah"] == "3150.00"
    assert change["answered_by"] is None
    assert order["price_uah"] == "3000.00"
    assert order["price_change_allowed"] is False

    accepted = (await answer(client, awaiting, customer)).json()

    assert accepted["price_uah"] == "3500.00"
    assert accepted["status"] == "awaiting_payment"
    assert accepted["payment_context"] == "initial"
    assert accepted["amount_due_uah"] == "3500.00"
    assert accepted["additional_amount_due"] is None
    assert accepted["price_change_allowed"] is True
    payment = await client.post(f"/api/v1/orders/{awaiting}/payment", headers=customer)
    assert payment.json()["amount_uah"] == "3500.00"
    assert mono.invoices[0]["amount"] == Decimal("3500.00")


async def test_an_open_payment_page_for_the_old_price_is_invalidated(
    client, mono, customer, provider, awaiting
):
    await client.post(f"/api/v1/orders/{awaiting}/payment", headers=customer)

    await change_price(client, awaiting, provider, customer, "3500")

    assert mono.removed == ["inv1"]
    old = (await client.get(f"/api/v1/orders/{awaiting}/payment", headers=customer)).json()
    assert old["status"] == "expired"
    again = await client.post(f"/api/v1/orders/{awaiting}/payment", headers=customer)
    assert [again.json()["amount_uah"], again.json()["page_url"]] == [
        "3500.00",
        "https://pay.mbnk.biz/inv2",
    ]


async def test_a_hold_for_an_invoice_replaced_by_a_price_change_still_counts(
    client, mono, customer, provider, awaiting
):
    """Mono may report a payment made just before the old payment page was invalidated."""
    await client.post(f"/api/v1/orders/{awaiting}/payment", headers=customer)
    await change_price(client, awaiting, provider, customer, "3500")

    await send_webhook(client, mono, invoice("inv1", "hold", "2026-11-10T12:05:00Z"))

    seen = await get_order(client, awaiting, customer)
    assert seen["status"] == "awaiting_payment"
    assert seen["payment_context"] == "additional"
    assert seen["payment_return_status"] == "paid"
    assert seen["amount_due_uah"] == "500.00"


# Acceptance 2 and 3: an increase on a paid order asks for the difference only.


async def test_the_customer_accepts_a_higher_price_on_a_paid_order(
    client, customer, provider, paid
):
    order = await change_price(client, paid, provider, customer, "3500")

    assert order["status"] == "awaiting_payment"
    assert order["payment_context"] == "additional"
    assert order["payment_return_status"] == "paid"
    assert order["additional_amount_due"] == "500.00"
    assert order["amount_due_uah"] == "500.00"
    assert order["price_uah"] == "3500.00"
    assert order["provider_payout_uah"] == "3150.00"
    [change] = order["price_changes"]
    assert change["status"] == "accepted"
    assert [change["old_price_uah"], change["new_price_uah"]] == ["3000.00", "3500.00"]
    assert change["proposed_by"]["id"] == order["provider"]["id"]
    assert change["answered_by"]["id"] == order["customer"]["id"]
    assert change["proposed_at"] is not None
    assert change["answered_at"] is not None
    assert change["amount_due_uah"] == "500.00"
    assert change["refunded_uah"] is None


async def test_paying_the_difference_returns_the_order_to_paid(
    client, mono, customer, provider, paid
):
    paid_at = (await get_order(client, paid, customer))["paid_at"]
    await change_price(client, paid, provider, customer, "3500")

    started = await client.post(f"/api/v1/orders/{paid}/payment", headers=customer)
    assert started.json()["amount_uah"] == "500.00"
    assert "debit" not in mono.invoices[1] or mono.invoices[1]["debit"] is False
    await send_webhook(client, mono, invoice("inv2", "hold"))

    seen = await get_order(client, paid, customer)
    assert seen["status"] == "paid"
    assert seen["payment_context"] == "initial"
    assert seen["amount_due_uah"] is None
    assert seen["paid_at"] == paid_at
    assert [i["amount"] for i in mono.invoices] == [Decimal("3000.00"), Decimal("500.00")]
    assert mono.finalized == []

    start = await client.post(f"/api/v1/orders/{paid}/start", headers=provider)

    assert start.json()["status"] == "in_progress"
    assert mono.finalized == [("inv1", Decimal("3000.00")), ("inv2", Decimal("500.00"))]


# Acceptance 4: after work started the difference is charged at once.


async def test_a_higher_price_in_progress_returns_to_in_progress_once_paid(
    client, mono, customer, provider, started
):
    work_started_at = (await get_order(client, started, customer))["work_started_at"]

    order = await change_price(client, started, customer, provider, "4000")

    assert [order["status"], order["payment_return_status"]] == ["awaiting_payment", "in_progress"]
    assert order["amount_due_uah"] == "1000.00"
    payment = await client.post(f"/api/v1/orders/{started}/payment", headers=customer)
    assert payment.json()["amount_uah"] == "1000.00"
    assert mono.invoices[1]["debit"] is True

    await send_webhook(client, mono, invoice("inv2", "success"))

    seen = await get_order(client, started, customer)
    assert seen["status"] == "in_progress"
    assert seen["work_started_at"] == work_started_at
    assert mono.finalized == [("inv1", Decimal("3000.00"))]
    again = await client.post(f"/api/v1/orders/{started}/start", headers=provider)
    assert [again.status_code, error_type(again)] == [409, "order_not_paid"]


# Acceptance 5: done is blocked while an accepted increase is unpaid.


async def test_an_unpaid_increase_blocks_accepting_and_auto_completing_the_work(
    client, mono, sessionmaker, customer, provider, started
):
    await client.post(f"/api/v1/orders/{started}/review", headers=provider)
    await change_price(client, started, provider, customer, "3600")
    await set_order(sessionmaker, started, review_started_at=NOW - timedelta(days=30))

    accepted = await client.post(f"/api/v1/orders/{started}/accept", headers=customer)
    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert [accepted.status_code, error_type(accepted)] == [409, "additional_payment_unpaid"]
    assert completed == []
    seen = await get_order(client, started, customer)
    assert [seen["status"], seen["payment_return_status"]] == ["awaiting_payment", "in_review"]

    await pay_difference(client, mono, customer, started, "success")

    assert (await get_order(client, started, customer))["status"] == "in_review"
    done = await client.post(f"/api/v1/orders/{started}/accept", headers=customer)
    assert done.json()["status"] == "done"


# Acceptance 6: a lower price.


async def test_a_lower_price_on_held_funds_is_finalized_at_start(
    client, mono, customer, provider, paid
):
    order = await change_price(client, paid, customer, provider, "2500")

    assert [order["status"], order["price_uah"]] == ["paid", "2500.00"]
    assert order["provider_payout_uah"] == "2250.00"
    assert mono.refunds == mono.canceled == []

    await client.post(f"/api/v1/orders/{paid}/start", headers=provider)

    assert mono.finalized == [("inv1", Decimal("2500.00"))]


async def test_start_releases_a_hold_no_longer_needed(client, mono, customer, provider, paid):
    await change_price(client, paid, provider, customer, "3500")
    await pay_difference(client, mono, customer, paid, "hold")
    await change_price(client, paid, customer, provider, "2800")

    started = (await client.post(f"/api/v1/orders/{paid}/start", headers=provider)).json()

    assert mono.finalized == [("inv1", Decimal("2800.00"))]
    assert mono.canceled == ["inv2"]
    [release] = started["refunds"]
    assert [release["kind"], release["reason"], release["amount_uah"]] == [
        "hold_release",
        "price_change",
        "500.00",
    ]


async def test_a_lower_price_while_the_difference_is_due_returns_to_paid(
    client, mono, customer, provider, paid
):
    await change_price(client, paid, provider, customer, "3500")
    await client.post(f"/api/v1/orders/{paid}/payment", headers=customer)

    order = await change_price(client, paid, customer, provider, "2900")

    assert [order["status"], order["payment_context"]] == ["paid", "initial"]
    assert order["amount_due_uah"] is None
    assert mono.removed == ["inv2"]


async def test_a_lower_price_after_the_charge_is_refunded_in_part(
    client, mono, customer, provider, started
):
    order = await change_price(client, started, customer, provider, "2500")

    assert [order["status"], order["price_uah"]] == ["in_progress", "2500.00"]
    assert mono.refunds == [("inv1", Decimal("500.00"))]
    assert order["price_changes"][0]["refunded_uah"] == "500.00"
    assert order["platform_fee_uah"] == "250.00"
    # ADY-029: the partial refund is an ordinary refund row, with the extRef sent to Mono.
    [refund] = order["refunds"]
    assert [refund["kind"], refund["reason"], refund["amount_uah"]] == [
        "charge_refund",
        "price_change",
        "500.00",
    ]
    assert mono.cancel_requests[0]["ext_ref"] == refund["id"].replace("-", "")
    payment = (await client.get(f"/api/v1/orders/{started}/payment", headers=customer)).json()
    assert payment["status"] == "success"


async def test_a_pending_partial_refund_already_counts(client, mono, customer, provider, started):
    """Mono may take days to finish a refund; it must not be asked for twice."""
    mono.cancel_answer = "processing"
    mono.statuses["inv1"] = invoice("inv1", "success")
    await change_price(client, started, customer, provider, "2500")

    order = await change_price(client, started, provider, customer, "2600")

    assert order["refunds"][0]["status"] == "pending"
    assert [order["status"], order["amount_due_uah"]] == ["awaiting_payment", "100.00"]


async def test_a_failed_partial_refund_leaves_the_money_charged(
    client, mono, customer, provider, started
):
    mono.cancel_answer = "processing"
    order = await change_price(client, started, customer, provider, "2500")
    refund = order["refunds"][0]
    failed = invoice(
        "inv1",
        "success",
        "2026-11-11T12:00:00Z",
        cancelList=[
            {"extRef": refund["id"].replace("-", ""), "status": "failure", "amount": 50000}
        ],
    )
    await send_webhook(client, mono, failed)

    seen = await get_order(client, started, customer)
    assert seen["refunds"][0]["status"] == "failed"
    # The money is still charged, so raising the price back asks for nothing more.
    again = await change_price(client, started, provider, customer, "3000")
    assert [again["status"], again["amount_due_uah"]] == ["in_progress", None]


async def test_a_full_refund_dispute_after_a_lower_price_returns_only_the_rest(
    client, sessionmaker, mono, storage, customer, provider, moderator, started
):
    await change_price(client, started, customer, provider, "2500")
    await propose(client, started, provider, "2700")
    disputed = await client.post(
        f"/api/v1/orders/{started}/dispute",
        data={"explanation": "The banner went live on the wrong page."},
        headers=customer,
    )
    assert disputed.status_code == 201
    await end_evidence_period(sessionmaker, started)

    resolved = await client.post(
        f"/api/v1/orders/{started}/dispute/resolve",
        json={"outcome": "full_refund", "note": "Everything goes back to the customer."},
        headers=moderator,
    )

    assert resolved.status_code == 200, resolved.text
    assert mono.refunds == [("inv1", Decimal("500.00")), ("inv1", Decimal("2500.00"))]
    seen = await get_order(client, started, customer)
    assert [seen["status"], seen["dispute_outcome"]] == ["done", "full_refund"]
    assert [seen["platform_fee_uah"], seen["provider_payout_uah"]] == ["0.00", "0.00"]
    assert [c["status"] for c in seen["price_changes"]] == ["accepted", "closed"]
    assert sum(Decimal(r["amount_uah"]) for r in seen["refunds"]) == Decimal("3000.00")


async def test_a_refund_takes_the_newest_charge_first(client, mono, customer, provider, started):
    await change_price(client, started, provider, customer, "3500")
    await pay_difference(client, mono, customer, started, "success")

    await change_price(client, started, customer, provider, "2800")

    assert mono.refunds == [("inv2", Decimal("500.00")), ("inv1", Decimal("200.00"))]
    latest = (await client.get(f"/api/v1/orders/{started}/payment", headers=customer)).json()
    assert latest["status"] == "reversed"

    await change_price(client, started, customer, provider, "2700")
    assert mono.refunds[-1] == ("inv1", Decimal("100.00"))


async def test_a_mono_failure_leaves_the_price_unchanged(
    client, mono, customer, provider, started, caplog
):
    await propose(client, started, customer, "2500")
    mono.down = True

    with caplog.at_level(logging.ERROR):
        response = await answer(client, started, provider)

    assert [response.status_code, error_type(response)] == [502, "payment_provider_error"]
    seen = await get_order(client, started, customer)
    assert seen["price_uah"] == "3000.00"
    assert seen["price_changes"][0]["status"] == "pending"
    assert "Mono failed while changing the price" in caplog.text


async def test_a_refund_needs_payments(app, client, mono, customer, provider, started):
    await propose(client, started, customer, "2500")
    app.dependency_overrides[get_mono] = lambda: None

    response = await answer(client, started, provider)

    assert [response.status_code, error_type(response)] == [503, "payments_unavailable"]


# Acceptance 7: no price change while disputed (FR-051).


async def test_a_disputed_order_takes_no_price_change(client, storage, customer, provider, started):
    await propose(client, started, provider, "3500")
    disputed = await client.post(
        f"/api/v1/orders/{started}/dispute",
        data={"explanation": "The banner went live on the wrong page."},
        headers=customer,
    )
    assert disputed.status_code == 201, disputed.text

    proposed = await propose(client, started, customer, "2000")
    accepted = await answer(client, started, customer)

    assert [proposed.status_code, error_type(proposed)] == [409, "order_disputed"]
    assert [accepted.status_code, error_type(accepted)] == [409, "order_disputed"]
    seen = await get_order(client, started, customer)
    assert seen["price_uah"] == "3000.00"
    assert seen["price_change_allowed"] is False
    assert "disputed" in seen["price_change_blocker"]
    withdrawn = await answer(client, started, provider, "withdraw")
    assert withdrawn.json()["price_changes"][0]["status"] == "withdrawn"


# Who may answer, and the other failure paths.


async def test_only_the_other_participant_accepts(client, customer, provider, outsider, paid):
    await propose(client, paid, provider, "3500")

    own = await answer(client, paid, provider)
    seen = await get_order(client, paid, customer)
    other = await client.post(
        f"{url(paid)}/{seen['price_changes'][0]['id']}/accept", headers=outsider
    )
    proposed = await propose(client, paid, outsider, "3600")

    assert [own.status_code, error_type(own)] == [403, "own_price_change"]
    assert [other.status_code, error_type(other)] == [403, "not_order_participant"]
    assert [proposed.status_code, error_type(proposed)] == [403, "not_order_participant"]


async def test_one_proposal_waits_at_a_time(client, customer, provider, paid):
    await propose(client, paid, provider, "3500")

    second = await propose(client, paid, customer, "3200")

    assert [second.status_code, error_type(second)] == [409, "price_change_pending"]


@pytest.mark.parametrize(
    ("price", "status", "type_"),
    [
        ("3000", 422, "price_unchanged"),
        ("0", 422, "greater_than"),
        ("12.345", 422, "decimal_max_places"),
        ("100000000", 422, "less_than_equal"),
    ],
)
async def test_an_invalid_price_is_refused(client, provider, paid, price, status, type_):
    response = await propose(client, paid, provider, price)

    assert [response.status_code, error_type(response)] == [status, type_]


async def test_declining_keeps_the_price(client, customer, provider, paid):
    await propose(client, paid, customer, "2000")

    own = await answer(client, paid, customer, "decline")
    declined = await answer(client, paid, provider, "decline")

    assert [own.status_code, error_type(own)] == [403, "own_price_change"]
    order = declined.json()
    assert order["price_uah"] == "3000.00"
    assert order["status"] == "paid"
    assert order["price_changes"][0]["status"] == "declined"
    assert order["price_changes"][0]["answered_by"]["id"] == order["provider"]["id"]
    assert order["price_change_allowed"] is True


async def test_only_the_proposer_withdraws(client, customer, provider, paid):
    await propose(client, paid, customer, "2000")
    pending = (await get_order(client, paid, customer))["price_changes"][0]["id"]

    other = await answer(client, paid, provider, "withdraw")
    withdrawn = await answer(client, paid, customer, "withdraw")
    late = await client.post(f"{url(paid)}/{pending}/accept", headers=provider)

    assert [other.status_code, error_type(other)] == [403, "not_price_change_proposer"]
    assert withdrawn.json()["price_changes"][0]["status"] == "withdrawn"
    assert [late.status_code, error_type(late)] == [409, "price_change_answered"]


async def test_an_ended_order_closes_its_proposal(client, mono, customer, provider, paid):
    await propose(client, paid, provider, "3500")
    pending = (await get_order(client, paid, customer))["price_changes"][0]["id"]

    await client.post(f"/api/v1/orders/{paid}/cancel", headers=customer)

    seen = await get_order(client, paid, customer)
    assert seen["price_changes"][0]["status"] == "closed"
    assert seen["price_change_blocker"] == "The price of an order that has ended cannot change."
    late = await client.post(f"{url(paid)}/{pending}/accept", headers=customer)
    again = await propose(client, paid, provider, "3600")
    assert [late.status_code, error_type(late)] == [409, "order_ended"]
    assert [again.status_code, error_type(again)] == [409, "order_ended"]


async def test_accepting_the_work_closes_a_proposal(client, customer, provider, started):
    await client.post(f"/api/v1/orders/{started}/review", headers=provider)
    await propose(client, started, provider, "3500")

    done = await client.post(f"/api/v1/orders/{started}/accept", headers=customer)

    assert done.json()["status"] == "done"
    assert done.json()["price_changes"][0]["status"] == "closed"


async def test_an_unknown_proposal_is_not_found(client, provider, paid):
    response = await client.post(
        f"{url(paid)}/00000000-0000-0000-0000-000000000000/accept", headers=provider
    )

    assert [response.status_code, error_type(response)] == [404, "price_change_not_found"]
