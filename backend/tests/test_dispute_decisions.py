"""ADY-032: a moderator decides a dispute with a written reason (FR-054, FR-091, FR-097).

A full release pays the provider, a full refund and a split return money to the customer's
card through Mono, and a request for more evidence keeps the order disputed with a new
counter-evidence period.
"""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from email.message import EmailMessage

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from test_disputes import end_evidence_period
from test_payments import FakeMono, error_type, invoice, send_webhook
from test_payouts import IBAN, save_iban
from test_price_changes import change_price
from test_refunds import customer as refund_customer
from test_refunds import disputed as refund_disputed
from test_refunds import moderator as refund_moderator
from test_refunds import paid as refund_paid
from test_refunds import provider as refund_provider
from test_start_work import get_order

from adify_api.audit.models import AuditEntry
from adify_api.core.config import get_settings
from adify_api.orders.disputes import evidence_deadline
from adify_api.orders.fees import split_refund
from adify_api.payments.models import Payment, Refund, RefundKind, RefundReason, RefundStatus
from adify_api.payments.mono import get_mono
from adify_api.payouts.service import payout_date

pytestmark = pytest.mark.anyio
customer = refund_customer
provider = refund_provider
moderator = refund_moderator
paid = refund_paid
disputed = refund_disputed

REASON = "The banner ran for 5 of the 7 agreed days; the provider keeps most of the price."


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture
def mono(app) -> FakeMono:
    fake = FakeMono()
    app.dependency_overrides[get_mono] = lambda: fake
    return fake


async def decide(client: AsyncClient, order: str, headers, outcome: str, note=REASON, **body):
    return await client.post(
        f"/api/v1/orders/{order}/dispute/resolve",
        json={"outcome": outcome, "note": note} | body,
        headers=headers,
    )


async def ask_for_evidence(client: AsyncClient, order: str, headers, note: str):
    return await client.post(
        f"/api/v1/orders/{order}/dispute/evidence-request", json={"note": note}, headers=headers
    )


async def seen_dispute(client: AsyncClient, order: str, headers) -> dict:
    response = await client.get(f"/api/v1/orders/{order}/dispute", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def notifications(client: AsyncClient, headers, kind: str) -> list[dict]:
    response = await client.get("/api/v1/notifications", headers=headers)
    return [item for item in response.json() if item["kind"] == kind]


async def audit_entry(sessionmaker, action: str) -> AuditEntry:
    async with sessionmaker() as session:
        [entry] = await session.scalars(select(AuditEntry).where(AuditEntry.action == action))
    return entry


# Dispute A: a full release makes the order done and pays the provider.


async def test_a_full_release_pays_the_provider(
    client: AsyncClient, sessionmaker, mono, customer, provider, moderator, disputed
):
    await save_iban(client, provider, IBAN)

    response = await decide(client, disputed, moderator, "full_release")

    assert response.status_code == 200, response.text
    body = response.json()
    assert [body["status"], body["dispute_outcome"]] == ["done", "full_release"]
    assert [body["refund_uah"], body["provider_share_uah"], body["refunds"]] == [
        "0.00",
        "3000.00",
        [],
    ]
    # Mono keeps the charge; nothing goes back to the customer.
    assert mono.cancel_requests == []
    order = await get_order(client, disputed, provider)
    assert order["completed_at"] is not None
    assert [order["platform_fee_uah"], order["provider_payout_uah"]] == ["300.00", "2700.00"]
    payout = order["payout"]
    assert [payout["status"], payout["amount_uah"], payout["platform_fee_uah"]] == [
        "scheduled",
        "2700.00",
        "300.00",
    ]
    assert payout["scheduled_for"] == payout_date(datetime.now(UTC)).isoformat()
    dispute = await seen_dispute(client, disputed, customer)
    assert [dispute["outcome"], dispute["refund_uah"], dispute["provider_share_uah"]] == [
        "full_release",
        "0.00",
        "3000.00",
    ]
    assert [dispute["resolution_note"], dispute["resolved_at"] is not None] == [REASON, True]
    entry = await audit_entry(sessionmaker, "dispute.resolved")
    assert entry.details == {
        "outcome": "full_release",
        "refunded": "0.00",
        "provider_share": "3000.00",
        "note": REASON,
    }


async def test_both_participants_hear_the_decision_with_its_reason(
    client: AsyncClient, outbox: list[EmailMessage], mono, customer, provider, moderator, disputed
):
    outbox.clear()

    await decide(client, disputed, moderator, "full_release")

    for headers in (customer, provider):
        [notice] = await notifications(client, headers, "dispute_resolved")
        assert notice["title"] == "A moderator decided the dispute"
        assert "the provider keeps the full price of 3,000 UAH" in notice["body"]
        assert f"Reason: {REASON}" in notice["body"]
        assert notice["link"] == f"/orders/{disputed}"
    assert sorted(email["To"] for email in outbox) == [
        "customer@example.com",
        "provider@example.com",
    ]


# Dispute B: a full refund makes the order done and returns the charge through Mono.


async def test_a_full_refund_returns_everything_and_pays_nothing(
    client: AsyncClient, mono, customer, provider, moderator, disputed
):
    await save_iban(client, provider, IBAN)

    response = await decide(client, disputed, moderator, "full_refund")

    assert response.status_code == 200, response.text
    assert [response.json()["refund_uah"], response.json()["provider_share_uah"]] == [
        "3000.00",
        "0.00",
    ]
    assert mono.refunds == [("inv1", Decimal("3000.00"))]
    order = await get_order(client, disputed, provider)
    assert [order["status"], order["dispute_outcome"], order["dispute_refund_uah"]] == [
        "done",
        "full_refund",
        "3000.00",
    ]
    assert order["payout"] is None
    [notice] = await notifications(client, customer, "dispute_resolved")
    assert "the customer gets the full price of 3,000 UAH back" in notice["body"]


# Dispute C: a 70/30 split refunds 30% and pays the provider for 70% less the fee.


async def test_a_split_refunds_the_customers_part_and_pays_the_rest(
    client: AsyncClient, sessionmaker, mono, customer, provider, moderator, disputed
):
    await save_iban(client, provider, IBAN)

    response = await decide(client, disputed, moderator, "split", provider_percent=70)

    assert response.status_code == 200, response.text
    body = response.json()
    assert [body["status"], body["dispute_outcome"]] == ["done", "split"]
    assert [body["refund_uah"], body["provider_share_uah"]] == ["900.00", "2100.00"]
    [refund] = body["refunds"]
    assert [refund["kind"], refund["reason"], refund["amount_uah"]] == [
        "charge_refund",
        "dispute_refund",
        "900.00",
    ]
    assert mono.refunds == [("inv1", Decimal("900.00"))]
    # The rest of the charge stays with Adify for the provider's payout.
    payment = (await client.get(f"/api/v1/orders/{disputed}/payment", headers=customer)).json()
    assert payment["status"] == "success"
    order = await get_order(client, disputed, provider)
    assert order["dispute_refund_uah"] == "900.00"
    # The 10% fee is taken only from what the provider keeps.
    assert [order["platform_fee_uah"], order["provider_payout_uah"]] == ["210.00", "1890.00"]
    assert [order["payout"]["amount_uah"], order["payout"]["platform_fee_uah"]] == [
        "1890.00",
        "210.00",
    ]
    dispute = await seen_dispute(client, disputed, customer)
    assert [dispute["outcome"], dispute["refund_uah"], dispute["provider_share_uah"]] == [
        "split",
        "900.00",
        "2100.00",
    ]
    [notice] = await notifications(client, provider, "dispute_resolved")
    assert "the customer gets 900 UAH back" in notice["body"]
    assert "the provider keeps 2,100 UAH" in notice["body"]
    entry = await audit_entry(sessionmaker, "dispute.resolved")
    assert [entry.details["refunded"], entry.details["provider_share"]] == ["900.00", "2100.00"]


async def test_a_split_refunds_the_newest_charge_first(
    client: AsyncClient, sessionmaker, mono, customer, provider, moderator, paid
):
    assert (await client.post(f"/api/v1/orders/{paid}/start", headers=provider)).is_success
    await change_price(client, paid, provider, customer, "4000")
    difference = await client.post(f"/api/v1/orders/{paid}/payment", headers=customer)
    assert difference.status_code == 201
    await send_webhook(client, mono, invoice("inv2", "success"))
    opened = await client.post(
        f"/api/v1/orders/{paid}/dispute", data={"explanation": "Half was done."}, headers=customer
    )
    assert opened.status_code == 201
    await end_evidence_period(sessionmaker, paid)

    response = await decide(client, paid, moderator, "split", provider_percent=50)

    assert response.status_code == 200, response.text
    # 2,000 UAH back: all of the 1,000 UAH increase, then 1,000 of the first charge.
    assert mono.refunds == [("inv2", Decimal("1000.00")), ("inv1", Decimal("1000.00"))]


@pytest.mark.parametrize(
    ("price", "percent", "refund"),
    [
        (Decimal("3000.00"), 70, Decimal("900.00")),
        (Decimal("999.99"), 33, Decimal("669.99")),
        (Decimal("100.01"), 50, Decimal("50.00")),
        (Decimal("0.03"), 1, Decimal("0.03")),
    ],
)
def test_the_two_parts_of_a_split_add_up_to_the_price(price, percent, refund):
    assert split_refund(price, percent) == refund


@pytest.mark.parametrize(
    ("outcome", "percent", "kind"),
    [
        ("split", None, "split_share_required"),
        ("split", 0, "split_share_invalid"),
        ("split", 100, "split_share_invalid"),
        ("full_release", 70, "split_share_not_allowed"),
        ("full_refund", 30, "split_share_not_allowed"),
    ],
)
async def test_the_provider_share_belongs_to_a_split_only(
    client: AsyncClient, mono, customer, moderator, disputed, outcome, percent, kind
):
    response = await decide(client, disputed, moderator, outcome, provider_percent=percent)

    assert [response.status_code, error_type(response)] == [422, kind]
    assert (await get_order(client, disputed, customer))["status"] == "disputed"
    assert mono.cancel_requests == []


async def test_a_split_after_a_failed_attempt_refunds_only_the_rest(
    client: AsyncClient, sessionmaker, mono, customer, moderator, disputed
):
    await record_dispute_refund(sessionmaker, disputed, Decimal("500.00"))

    response = await decide(client, disputed, moderator, "split", provider_percent=70)

    assert response.status_code == 200, response.text
    assert mono.refunds == [("inv1", Decimal("400.00"))]
    order = await get_order(client, disputed, customer)
    assert sum(Decimal(r["amount_uah"]) for r in order["refunds"]) == Decimal("900.00")


@pytest.mark.parametrize(("outcome", "percent"), [("full_release", None), ("split", 90)])
async def test_a_decision_cannot_return_less_than_was_already_refunded(
    client: AsyncClient, sessionmaker, mono, customer, moderator, disputed, outcome, percent
):
    await record_dispute_refund(sessionmaker, disputed, Decimal("500.00"))

    response = await decide(client, disputed, moderator, outcome, provider_percent=percent)

    assert [response.status_code, error_type(response)] == [409, "refund_already_made"]
    assert "500 UAH was already returned" in response.json()["detail"][0]["msg"]
    assert mono.cancel_requests == []


async def test_a_mono_failure_leaves_a_split_undecided(
    client: AsyncClient, mono, customer, moderator, disputed
):
    mono.down = True

    failed = await decide(client, disputed, moderator, "split", provider_percent=70)

    assert [failed.status_code, error_type(failed)] == [502, "payment_provider_error"]
    order = await get_order(client, disputed, customer)
    assert [order["status"], order["dispute_outcome"], order["payout"]] == ["disputed", None, None]


async def test_without_mono_a_split_is_not_decided(
    client: AsyncClient, app, mono, customer, moderator, disputed
):
    app.dependency_overrides[get_mono] = lambda: None

    response = await decide(client, disputed, moderator, "split", provider_percent=70)

    assert [response.status_code, error_type(response)] == [503, "payments_unavailable"]


async def test_a_full_release_needs_no_mono(
    client: AsyncClient, app, mono, provider, moderator, disputed
):
    app.dependency_overrides[get_mono] = lambda: None

    response = await decide(client, disputed, moderator, "full_release")

    assert response.json()["status"] == "done"


# Dispute D: asking for more evidence keeps the order disputed with a new period.


async def test_asking_for_more_evidence_starts_a_new_period(
    client: AsyncClient,
    sessionmaker,
    outbox: list[EmailMessage],
    mono,
    customer,
    provider,
    moderator,
    disputed,
):
    outbox.clear()
    note = "Send the publisher's statistics for the whole week."
    before = datetime.now(UTC)

    response = await ask_for_evidence(client, disputed, moderator, note)

    assert response.status_code == 200, response.text
    body = response.json()
    due = datetime.fromisoformat(body["evidence_due_at"])
    assert evidence_deadline(before, 3) <= due <= evidence_deadline(datetime.now(UTC), 3)
    assert body["evidence_period_open"] is True
    [request] = body["evidence_requests"]
    assert [request["note"], request["due_at"]] == [note, body["evidence_due_at"]]
    order = await get_order(client, disputed, customer)
    assert [order["status"], order["dispute_outcome"]] == ["disputed", None]
    assert mono.cancel_requests == []
    for headers in (customer, provider):
        [notice] = await notifications(client, headers, "dispute_evidence_requested")
        assert notice["title"] == "A moderator asked for more evidence"
        assert note in notice["body"]
        assert "Kyiv time" in notice["body"]
    assert len(outbox) == 2
    entry = await audit_entry(sessionmaker, "dispute.evidence_requested")
    assert entry.details == {"note": note, "due_at": due.isoformat()}


async def test_both_participants_can_add_evidence_after_the_request(
    client: AsyncClient, mono, customer, provider, moderator, disputed
):
    path = f"/api/v1/orders/{disputed}/dispute/counter-evidence"
    # The customer opened the dispute, so only the provider answers at first.
    early = await client.post(path, data={"note": "More from me."}, headers=customer)
    assert [early.status_code, error_type(early)] == [403, "counter_evidence_not_yours"]

    await ask_for_evidence(client, disputed, moderator, "Both of you: send the statistics.")

    for headers, note in ((customer, "Statistics attached."), (provider, "Mine too.")):
        added = await client.post(path, data={"note": note}, headers=headers)
        assert added.status_code == 201, added.text
    notes = [
        e["note"] for e in (await seen_dispute(client, disputed, customer))["counter_evidence"]
    ]
    assert notes == ["Statistics attached.", "Mine too."]


async def test_the_moderator_decides_only_after_the_new_period(
    client: AsyncClient, sessionmaker, mono, customer, moderator, disputed
):
    await ask_for_evidence(client, disputed, moderator, "Send the statistics.")

    early = await decide(client, disputed, moderator, "full_release")
    again = await ask_for_evidence(client, disputed, moderator, "And the invoices.")

    assert [early.status_code, error_type(early)] == [409, "counter_evidence_period_open"]
    assert [again.status_code, error_type(again)] == [409, "counter_evidence_period_open"]
    await end_evidence_period(sessionmaker, disputed)
    decided = await decide(client, disputed, moderator, "full_release")
    assert decided.json()["status"] == "done"
    dispute = await seen_dispute(client, disputed, customer)
    assert [r["note"] for r in dispute["evidence_requests"]] == ["Send the statistics."]


async def test_evidence_is_asked_for_only_after_the_first_period(
    client: AsyncClient, mono, customer, provider, moderator, paid
):
    assert (await client.post(f"/api/v1/orders/{paid}/start", headers=provider)).is_success
    await client.post(
        f"/api/v1/orders/{paid}/dispute", data={"explanation": "Not published."}, headers=customer
    )

    response = await ask_for_evidence(client, paid, moderator, "Send the statistics.")

    assert [response.status_code, error_type(response)] == [409, "counter_evidence_period_open"]


async def test_only_a_disputed_order_takes_an_evidence_request(
    client: AsyncClient, mono, moderator, disputed
):
    await decide(client, disputed, moderator, "full_release")

    response = await ask_for_evidence(client, disputed, moderator, "Send the statistics.")

    assert [response.status_code, error_type(response)] == [409, "order_not_disputed"]


@pytest.mark.parametrize("side", ["customer", "provider"])
async def test_participants_cannot_ask_for_evidence(
    client: AsyncClient, request, mono, disputed, side
):
    response = await ask_for_evidence(
        client, disputed, request.getfixturevalue(side), "Send the statistics."
    )

    assert [response.status_code, error_type(response)] == [403, "moderation_required"]


# Deciding without a written reason is blocked, whatever the decision.


@pytest.mark.parametrize(
    ("outcome", "percent"),
    [("full_release", None), ("full_refund", None), ("split", 70), ("request", None)],
)
@pytest.mark.parametrize("note", ["", "   "])
async def test_every_decision_needs_a_written_reason(
    client: AsyncClient, mono, customer, moderator, disputed, outcome, percent, note
):
    if outcome == "request":
        response = await ask_for_evidence(client, disputed, moderator, note)
    else:
        response = await decide(
            client, disputed, moderator, outcome, note, provider_percent=percent
        )

    assert [response.status_code, error_type(response)] == [422, "resolution_note_required"]
    assert response.json()["detail"][0]["msg"] == "Explain the decision."
    order = await get_order(client, disputed, customer)
    assert [order["status"], order["dispute_outcome"]] == ["disputed", None]
    assert mono.cancel_requests == []


async def test_an_overlong_reason_is_refused(client: AsyncClient, mono, moderator, disputed):
    response = await ask_for_evidence(client, disputed, moderator, "x" * 2001)

    assert [response.status_code, error_type(response)] == [422, "resolution_note_too_long"]


async def record_dispute_refund(sessionmaker, order: str, amount: Decimal) -> None:
    """As if an earlier decision's refund went through before Mono failed on the next one."""
    async with sessionmaker() as session:
        payment = await session.scalar(select(Payment).where(Payment.order_id == uuid.UUID(order)))
        session.add(
            Refund(
                id=uuid.uuid4(),
                order_id=payment.order_id,
                payment_id=payment.id,
                kind=RefundKind.CHARGE_REFUND,
                status=RefundStatus.SUCCEEDED,
                reason=RefundReason.DISPUTE_REFUND,
                amount=amount,
                created_at=datetime.now(UTC),
                completed_at=datetime.now(UTC),
            )
        )
        await session.commit()
