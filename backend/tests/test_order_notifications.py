"""ADY-065 (COM-003, FR-128): order and chat events notify the other participant."""

from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from httpx import AsyncClient
from test_orders import OFFER, sign_up
from test_payments import FakeMono
from test_start_work import create_order, pay, set_order

from adify_api.core.config import get_settings
from adify_api.orders.workflow import cancel_unstarted_orders
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio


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


async def inbox(client: AsyncClient, headers) -> list[dict]:
    return (await client.get("/api/v1/notifications", headers=headers)).json()


async def kinds(client: AsyncClient, headers) -> list[str]:
    return [item["kind"] for item in await inbox(client, headers)]


async def test_starting_a_chat_notifies_the_listing_owner(client, customer, provider, outbox):
    listing = (await client.post("/api/v1/listings/offers", json=OFFER, headers=provider)).json()
    outbox.clear()

    chat = (await client.post(f"/api/v1/listings/{listing['id']}/chats", headers=customer)).json()
    await client.post(f"/api/v1/listings/{listing['id']}/chats", headers=customer)

    [item] = await inbox(client, provider)
    assert item["kind"] == "chat_started"
    assert item["link"] == f"/chats/{chat['id']}"
    assert OFFER["title"] in item["body"]
    assert await kinds(client, customer) == []
    assert [message["To"] for message in outbox] == ["provider@example.com"]


async def test_a_new_order_notifies_the_customer(client, customer, provider):
    order = await create_order(client, customer, provider, creative=False)

    created = (await inbox(client, customer))[0]
    assert created["kind"] == "order_created"
    assert created["link"] == f"/orders/{order}"
    assert "3,000 UAH" in created["body"] and "Pay it" in created["body"]
    assert "order_created" not in await kinds(client, provider)


async def test_payment_notifies_the_provider_with_the_start_deadline(
    client, mono, customer, provider
):
    order = await create_order(client, customer, provider)

    await pay(client, mono, customer, order)

    paid = (await inbox(client, provider))[0]
    assert paid["kind"] == "order_paid"
    deadline = datetime.now(UTC) + timedelta(days=7)
    assert f"Start by {deadline:%B} {deadline.day}, {deadline.year}" in paid["body"]
    assert "order_paid" not in await kinds(client, customer)


async def test_the_review_cycle_notifies_the_other_side_each_time(client, mono, customer, provider):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)

    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    asked = await client.post(
        f"/api/v1/orders/{order}/change-requests",
        json={"message": "Use the new logo, please."},
        headers=customer,
    )
    request = asked.json()["change_requests"][0]["id"]
    await client.post(f"/api/v1/orders/{order}/change-requests/{request}/agree", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    again = await client.post(
        f"/api/v1/orders/{order}/change-requests", json={"message": "Bigger."}, headers=customer
    )
    second = again.json()["change_requests"][1]["id"]
    await client.post(f"/api/v1/orders/{order}/change-requests/{second}/decline", headers=provider)
    await client.post(f"/api/v1/orders/{order}/accept", headers=customer)

    assert await kinds(client, customer) == [
        "changes_declined",
        "work_submitted",
        "changes_agreed",
        "work_submitted",
        "work_started",
        "order_created",
    ]
    assert await kinds(client, provider) == [
        "work_accepted",
        "changes_requested",
        "changes_requested",
        "order_paid",
        "chat_started",
    ]
    requested = (await inbox(client, provider))[2]
    assert "Use the new logo, please." in requested["body"]


async def test_canceling_notifies_the_provider(client, mono, customer, provider):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)

    await client.post(f"/api/v1/orders/{order}/cancel", headers=customer)

    canceled = (await inbox(client, provider))[0]
    assert canceled["kind"] == "order_canceled"
    assert "Mono released the held funds" in canceled["body"]


async def test_rejecting_notifies_the_customer(client, mono, customer, provider):
    order = await create_order(client, customer, provider, creative=False)

    await client.post(f"/api/v1/orders/{order}/reject", headers=provider)

    rejected = (await inbox(client, customer))[0]
    assert rejected["kind"] == "order_rejected"
    assert "Mono released" not in rejected["body"]


async def test_the_start_timeout_notifies_both_participants(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await set_order(sessionmaker, order, paid_at=datetime.now(UTC) - timedelta(days=8))

    async with sessionmaker() as session:
        await cancel_unstarted_orders(session, mono)

    for headers in (customer, provider):
        latest = (await inbox(client, headers))[0]
        assert latest["kind"] == "order_timed_out"
        assert "within 7 days of payment" in latest["body"]


async def test_a_mail_outage_never_blocks_the_action(client, mono, customer, provider, monkeypatch):
    from adify_api.core import mail

    def broken(message: EmailMessage):
        raise OSError("smtp is down")

    order = await create_order(client, customer, provider)
    monkeypatch.setattr(mail, "_send", broken)

    response = await client.post(f"/api/v1/orders/{order}/reject", headers=provider)

    assert response.status_code == 200
    assert (await inbox(client, customer))[0]["email_status"] == "failed"
