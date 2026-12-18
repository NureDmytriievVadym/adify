"""ADY-029: refunds go back to the customer's original card (FR-096–FR-098)."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from test_disputes import end_evidence_period
from test_orders import sign_up
from test_payments import FakeMono, error_type, invoice, send_webhook
from test_platform_settings import staff
from test_start_work import create_order, get_order

from adify_api.accounts.models import AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.core.config import get_settings
from adify_api.payments.models import Payment, PaymentStatus
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

CARD = "444403******1902"
NOTE = "The banner never went live; the customer gets everything back."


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


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )


@pytest.fixture
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


async def pay_with_card(client: AsyncClient, mono: FakeMono, customer, order: str) -> str:
    """Pays through the hold flow; Mono's webhook names the masked card."""
    started = await client.post(f"/api/v1/orders/{order}/payment", headers=customer)
    invoice_id = started.json()["page_url"].rsplit("/", 1)[1]
    paid = invoice(invoice_id, "hold", paymentInfo={"maskedPan": CARD, "paymentMethod": "pan"})
    assert (await send_webhook(client, mono, paid)).status_code == 200
    return invoice_id


@pytest.fixture
async def paid(client, mono, customer, provider) -> str:
    order = await create_order(client, customer, provider)
    await pay_with_card(client, mono, customer, order)
    return order


@pytest.fixture
async def disputed(client, sessionmaker, mono, customer, provider, paid) -> str:
    assert (await client.post(f"/api/v1/orders/{paid}/start", headers=provider)).is_success
    opened = await client.post(
        f"/api/v1/orders/{paid}/dispute",
        data={"explanation": "The banner was never published."},
        headers=customer,
    )
    assert opened.status_code == 201
    # ADY-031: a moderator decides after the counter-evidence period.
    await end_evidence_period(sessionmaker, paid)
    return paid


async def resolve(client: AsyncClient, order: str, headers, note: str = NOTE, **body):
    return await client.post(
        f"/api/v1/orders/{order}/dispute/resolve",
        json={"outcome": "full_refund", "note": note} | body,
        headers=headers,
    )


# Acceptance 1: canceling a paid order cancels the Mono hold, recorded as a refund.


async def test_canceling_a_paid_order_records_the_released_hold(
    client: AsyncClient, mono, customer, provider, paid
):
    response = await client.post(f"/api/v1/orders/{paid}/cancel", headers=customer)

    assert response.status_code == 200
    [refund] = response.json()["refunds"]
    assert refund["kind"] == "hold_release"
    assert refund["status"] == "succeeded"
    assert refund["reason"] == "order_ended"
    assert refund["amount_uah"] == "3000.00"
    assert refund["card"] == CARD
    assert refund["completed_at"] is not None
    # A hold is released whole: no amount, and the refund's id as Mono's extRef.
    [request] = mono.cancel_requests
    assert request == {"invoice": "inv1", "amount": None, "ext_ref": uuid.UUID(refund["id"]).hex}
    # The provider sees the status and amount, never the customer's card.
    [seen] = (await get_order(client, paid, provider))["refunds"]
    assert seen["status"] == "succeeded"
    assert seen["card"] is None


async def test_rejecting_a_paid_order_shows_the_customer_the_release(
    client: AsyncClient, mono, customer, provider, paid
):
    await client.post(f"/api/v1/orders/{paid}/reject", headers=provider)

    [refund] = (await get_order(client, paid, customer))["refunds"]
    assert [refund["kind"], refund["status"], refund["card"]] == ["hold_release", "succeeded", CARD]


async def test_canceling_an_unpaid_order_refunds_nothing(
    client: AsyncClient, mono, customer, provider
):
    order = await create_order(client, customer, provider)
    await client.post(f"/api/v1/orders/{order}/payment", headers=customer)

    response = await client.post(f"/api/v1/orders/{order}/cancel", headers=customer)

    assert response.json()["refunds"] == []
    assert mono.removed == ["inv1"]
    assert mono.cancel_requests == []


async def test_a_failed_release_records_no_refund_and_a_retry_releases_once(
    client: AsyncClient, mono, customer, paid
):
    mono.cancel_answer = "failure"
    failed = await client.post(f"/api/v1/orders/{paid}/cancel", headers=customer)
    assert [failed.status_code, error_type(failed)] == [502, "payment_provider_error"]
    seen = await get_order(client, paid, customer)
    assert [seen["status"], seen["refunds"]] == ["paid", []]

    mono.cancel_answer = "success"
    response = await client.post(f"/api/v1/orders/{paid}/cancel", headers=customer)

    assert response.json()["status"] == "canceled"
    assert len(response.json()["refunds"]) == 1


async def test_a_payment_arriving_after_cancel_is_released_as_a_late_payment(
    client: AsyncClient, mono, customer, provider
):
    order = await create_order(client, customer, provider)
    await client.post(f"/api/v1/orders/{order}/payment", headers=customer)
    await client.post(f"/api/v1/orders/{order}/cancel", headers=customer)

    late = invoice("inv1", "hold", "2026-11-14T12:00:00Z", paymentInfo={"maskedPan": CARD})
    await send_webhook(client, mono, late)
    await send_webhook(client, mono, late)  # Mono retries a webhook; it is released once

    [refund] = (await get_order(client, order, customer))["refunds"]
    assert [refund["reason"], refund["kind"], refund["card"]] == [
        "late_payment",
        "hold_release",
        CARD,
    ]
    assert mono.canceled == ["inv1"]


# Acceptance 2: a moderator resolves a dispute with a full refund of the charged amount.


async def test_a_moderator_resolves_a_dispute_with_a_full_refund(
    client: AsyncClient, mono, sessionmaker, customer, provider, moderator, disputed
):
    mono.cancel_answer = "processing"

    response = await resolve(client, disputed, moderator)

    assert response.status_code == 200, response.text
    body = response.json()
    assert [body["status"], body["dispute_outcome"]] == ["done", "full_refund"]
    [refund] = body["refunds"]
    assert [refund["kind"], refund["status"], refund["reason"], refund["amount_uah"]] == [
        "charge_refund",
        "pending",
        "dispute_refund",
        "3000.00",
    ]
    # Mono refunds the charged amount, identified by the refund's extRef.
    [request] = mono.cancel_requests
    assert request == {
        "invoice": "inv1",
        "amount": Decimal("3000.00"),
        "ext_ref": uuid.UUID(refund["id"]).hex,
    }
    mono.statuses["inv1"] = invoice("inv1", "success", "2026-11-12T12:00:00Z")
    seen = await get_order(client, disputed, customer)
    assert seen["refunds"][0]["status"] == "pending"
    assert [seen["status"], seen["dispute_outcome"]] == ["done", "full_refund"]
    assert seen["refunds"][0]["card"] == CARD
    # Nothing is withheld or paid out from a fully refunded order.
    assert [seen["platform_fee_uah"], seen["provider_payout_uah"]] == ["0.00", "0.00"]
    dispute = (await client.get(f"/api/v1/orders/{disputed}/dispute", headers=provider)).json()
    assert dispute["resolution_note"] == NOTE
    assert dispute["resolved_at"] is not None
    async with sessionmaker() as session:
        [entry] = await session.scalars(
            select(AuditEntry).where(AuditEntry.action == "dispute.resolved")
        )
    assert entry.target_id == disputed
    assert entry.details == {
        "outcome": "full_refund",
        "refunded": "3000.00",
        "provider_share": "0.00",
        "note": NOTE,
    }


async def test_the_refund_completes_when_the_order_is_viewed(
    client: AsyncClient, mono, customer, moderator, disputed
):
    mono.cancel_answer = "processing"
    refund = (await resolve(client, disputed, moderator)).json()["refunds"][0]
    entry = {
        "status": "success",
        "amount": 300000,
        "extRef": uuid.UUID(refund["id"]).hex,
        "modifiedDate": "2026-11-20T09:00:00Z",
    }
    mono.statuses["inv1"] = invoice("inv1", "reversed", "2026-11-20T09:00:00Z", cancelList=[entry])

    [seen] = (await get_order(client, disputed, customer))["refunds"]

    assert seen["status"] == "succeeded"
    assert datetime.fromisoformat(seen["completed_at"]) == datetime(2026, 11, 20, 9, tzinfo=UTC)
    payment = (await client.get(f"/api/v1/orders/{disputed}/payment", headers=customer)).json()
    assert payment["status"] == "reversed"


async def test_a_reversed_webhook_completes_the_refund(
    client: AsyncClient, mono, customer, moderator, disputed
):
    mono.cancel_answer = "processing"
    await resolve(client, disputed, moderator)

    await send_webhook(client, mono, invoice("inv1", "reversed", "2026-11-21T10:00:00Z"))

    [seen] = (await get_order(client, disputed, customer))["refunds"]
    assert seen["status"] == "succeeded"


async def test_a_refund_mono_fails_is_shown_as_failed(
    client: AsyncClient, mono, customer, moderator, disputed, caplog
):
    mono.cancel_answer = "processing"
    refund = (await resolve(client, disputed, moderator)).json()["refunds"][0]
    entry = {
        "status": "failure",
        "amount": 300000,
        "extRef": uuid.UUID(refund["id"]).hex,
        "failureReason": "Card closed",
    }
    await send_webhook(
        client, mono, invoice("inv1", "success", "2026-11-21T10:00:00Z", cancelList=[entry])
    )
    # A later, older-looking update cannot undo the final result.
    entry |= {"status": "processing"}
    await send_webhook(
        client, mono, invoice("inv1", "success", "2026-11-21T09:00:00Z", cancelList=[entry])
    )

    [seen] = (await get_order(client, disputed, customer))["refunds"]
    assert [seen["status"], seen["failure_reason"]] == ["failed", "Card closed"]
    assert "Card closed" in caplog.text


async def test_mono_finishing_at_once_completes_the_refund(
    client: AsyncClient, mono, admin, customer, disputed
):
    """An administrator may decide too; Mono may also answer a refund with success."""
    response = await resolve(client, disputed, admin)

    [refund] = response.json()["refunds"]
    assert refund["status"] == "succeeded"
    payment = (await client.get(f"/api/v1/orders/{disputed}/payment", headers=customer)).json()
    assert payment["status"] == "reversed"


async def test_every_payment_of_the_order_is_returned(
    client: AsyncClient, mono, sessionmaker, moderator, customer, disputed
):
    """An accepted price increase adds a second payment; a hold still in place is released."""
    async with sessionmaker() as session:
        session.add(
            Payment(
                order_id=uuid.UUID(disputed),
                invoice_id="inv-extra",
                page_url="https://pay.mbnk.biz/inv-extra",
                amount=Decimal("500.00"),
                status=PaymentStatus.HOLD,
                created_at=datetime(2026, 11, 12, tzinfo=UTC),
            )
        )
        await session.commit()

    response = await resolve(client, disputed, moderator)

    assert response.status_code == 200
    requests = {r["invoice"]: r["amount"] for r in mono.cancel_requests}
    assert requests == {"inv1": Decimal("3000.00"), "inv-extra": None}
    kinds = sorted((r["kind"], r["amount_uah"]) for r in response.json()["refunds"])
    assert kinds == [("charge_refund", "3000.00"), ("hold_release", "500.00")]
    assert len((await get_order(client, disputed, customer))["refunds"]) == 2


@pytest.mark.parametrize("side", ["customer", "provider"])
async def test_participants_cannot_resolve_a_dispute(
    client: AsyncClient, request, mono, disputed, side
):
    response = await resolve(client, disputed, request.getfixturevalue(side))

    assert [response.status_code, error_type(response)] == [403, "moderation_required"]
    assert mono.cancel_requests == []


async def test_only_a_disputed_order_can_be_resolved(
    client: AsyncClient, mono, provider, moderator, paid
):
    await client.post(f"/api/v1/orders/{paid}/start", headers=provider)

    response = await resolve(client, paid, moderator)

    assert [response.status_code, error_type(response)] == [409, "order_not_disputed"]
    assert mono.cancel_requests == []


async def test_a_resolved_dispute_cannot_be_resolved_again(
    client: AsyncClient, mono, moderator, disputed
):
    await resolve(client, disputed, moderator)

    again = await resolve(client, disputed, moderator)

    assert [again.status_code, error_type(again)] == [409, "order_not_disputed"]
    assert len(mono.cancel_requests) == 1


async def test_the_decision_needs_a_note(client: AsyncClient, mono, moderator, disputed):
    response = await resolve(client, disputed, moderator, note="  ")

    assert [response.status_code, error_type(response)] == [422, "resolution_note_required"]


async def test_an_unknown_outcome_is_refused(client: AsyncClient, mono, moderator, disputed):
    response = await resolve(client, disputed, moderator, outcome="full_payout")

    assert response.status_code == 422


async def test_an_unknown_order_is_not_found(client: AsyncClient, mono, moderator):
    response = await resolve(client, str(uuid.uuid4()), moderator)

    assert [response.status_code, error_type(response)] == [404, "order_not_found"]


async def test_without_mono_the_dispute_stays_open(
    client: AsyncClient, app, mono, customer, moderator, disputed
):
    app.dependency_overrides[get_mono] = lambda: None

    response = await resolve(client, disputed, moderator)

    assert [response.status_code, error_type(response)] == [503, "payments_unavailable"]
    assert (await get_order(client, disputed, customer))["status"] == "disputed"


async def test_a_mono_failure_leaves_the_order_disputed_and_can_be_retried(
    client: AsyncClient, mono, customer, moderator, disputed
):
    mono.down = True
    failed = await resolve(client, disputed, moderator)

    assert [failed.status_code, error_type(failed)] == [502, "payment_provider_error"]
    seen = await get_order(client, disputed, customer)
    assert [seen["status"], seen["dispute_outcome"], seen["refunds"]] == ["disputed", None, []]

    mono.down = False
    retried = await resolve(client, disputed, moderator)

    assert retried.json()["status"] == "done"
    assert mono.canceled == ["inv1"]


async def test_nothing_to_refund_is_refused(
    client: AsyncClient, mono, sessionmaker, moderator, disputed
):
    async with sessionmaker() as session:
        payment = await session.scalar(select(Payment))
        payment.status = PaymentStatus.REVERSED
        await session.commit()

    response = await resolve(client, disputed, moderator)

    assert [response.status_code, error_type(response)] == [409, "nothing_to_refund"]
