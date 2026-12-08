"""ADY-056: work starts only once a validated creative is attached, when the order's
technical-requirements snapshot asks the customer for one (FR-124)."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from PIL import Image
from test_orders import OFFER, REQUEST, order_body, sign_up
from test_payments import FakeMono, error_type
from test_start_work import attach_creative, create_order, get_order, pay, set_order

from adify_api.core.config import get_settings
from adify_api.orders.workflow import cancel_unstarted_orders
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

BLOCKER = "No validated creative"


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
async def blocked(client, mono, customer, provider) -> str:
    """A paid website-banner order whose customer has not attached a creative yet."""
    order = await create_order(client, customer, provider, creative=False)
    await pay(client, mono, customer, order)
    return order


async def upload_banner(client: AsyncClient, customer, order: str, width: int, height: int):
    banner = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(banner, "PNG")
    return await client.post(
        f"/api/v1/orders/{order}/creatives",
        files={"file": ("banner.png", banner.getvalue())},
        headers=customer,
    )


async def start(client: AsyncClient, order: str, provider):
    return await client.post(f"/api/v1/orders/{order}/start", headers=provider)


async def test_without_a_creative_start_work_is_blocked(
    client: AsyncClient, mono, customer, provider, blocked
):
    as_provider = await get_order(client, blocked, provider)
    as_customer = await get_order(client, blocked, customer)
    response = await start(client, blocked, provider)

    assert as_provider["requirements"]["requires_creatives"] is True
    assert as_provider["work_start_blocker"] == BLOCKER
    assert as_customer["work_start_blocker"] == BLOCKER
    assert response.status_code == 409
    assert error_type(response) == "no_validated_creative"
    assert mono.finalized == []
    assert (await get_order(client, blocked, provider))["status"] == "paid"


async def test_a_failing_creative_keeps_start_work_blocked(
    client: AsyncClient, mono, customer, provider, blocked
):
    rejected = await upload_banner(client, customer, blocked, 100, 100)

    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["accepted"] is False
    seen = await get_order(client, blocked, provider)
    assert seen["creatives"] == []
    assert seen["work_start_blocker"] == BLOCKER
    response = await start(client, blocked, provider)
    assert response.status_code == 409
    assert error_type(response) == "no_validated_creative"
    assert mono.finalized == []


async def test_a_valid_creative_enables_start_work(
    client: AsyncClient, mono, customer, provider, blocked
):
    await upload_banner(client, customer, blocked, 100, 100)
    accepted = await upload_banner(client, customer, blocked, 728, 90)

    assert accepted.json()["accepted"] is True
    assert (await get_order(client, blocked, provider))["work_start_blocker"] is None
    response = await start(client, blocked, provider)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "in_progress"
    assert len(mono.finalized) == 1


async def offer_order(client: AsyncClient, customer, provider, category: str) -> str:
    listing = await client.post(
        "/api/v1/listings/offers", json=OFFER | {"category": category}, headers=provider
    )
    assert listing.status_code == 201, listing.text
    chat = await client.post(f"/api/v1/listings/{listing.json()['id']}/chats", headers=customer)
    created = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/orders", json=order_body(), headers=provider
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def request_order(client: AsyncClient, customer, provider) -> str:
    listing = await client.post("/api/v1/listings/requests", json=REQUEST, headers=customer)
    assert listing.status_code == 201, listing.text
    chat = await client.post(f"/api/v1/listings/{listing.json()['id']}/chats", headers=provider)
    created = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/orders", json=order_body(), headers=customer
    )
    assert created.status_code == 201, created.text
    return created.json()["id"]


@pytest.mark.parametrize(
    "listing",
    ["offer:sponsored-articles", "offer:video-integrations", "request:sponsored-articles"],
)
async def test_an_order_that_needs_no_creative_starts_without_one(
    client: AsyncClient, mono, customer, provider, listing
):
    kind, category = listing.split(":")
    if kind == "offer":
        order = await offer_order(client, customer, provider, category)
    else:
        order = await request_order(client, customer, provider)
    await pay(client, mono, customer, order)

    seen = await get_order(client, order, provider)
    response = await start(client, order, provider)

    assert seen["requirements"]["requires_creatives"] is False
    assert seen["creatives"] == []
    assert seen["work_start_blocker"] is None
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "in_progress"


async def test_the_timeout_says_the_creative_was_missing(
    client: AsyncClient, mono, customer, provider, sessionmaker, blocked
):
    ready = await create_order(client, customer, provider)
    await pay(client, mono, customer, ready)
    paid_at = datetime(2026, 11, 1, 12, tzinfo=UTC)
    await set_order(sessionmaker, blocked, paid_at=paid_at)
    await set_order(sessionmaker, ready, paid_at=paid_at)

    async with sessionmaker() as session:
        canceled = await cancel_unstarted_orders(session, mono, paid_at + timedelta(days=7))

    assert sorted(str(order.id) for order in canceled) == sorted([blocked, ready])
    waited = await get_order(client, blocked, customer)
    assert waited["status"] == "canceled"
    assert waited["cancel_reason"] == "no_validated_creative"
    assert waited["work_start_blocker"] is None
    assert (await get_order(client, ready, customer))["cancel_reason"] == "start_timeout"
    assert len(mono.canceled) == 2


async def test_a_creative_attached_before_the_timeout_counts(
    client: AsyncClient, mono, customer, provider, sessionmaker, blocked
):
    await attach_creative(client, customer, blocked)
    await set_order(sessionmaker, blocked, paid_at=datetime(2026, 11, 1, tzinfo=UTC))

    async with sessionmaker() as session:
        await cancel_unstarted_orders(session, mono, datetime(2026, 11, 9, tzinfo=UTC))

    assert (await get_order(client, blocked, customer))["cancel_reason"] == "start_timeout"
