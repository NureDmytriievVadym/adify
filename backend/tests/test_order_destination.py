from datetime import UTC, datetime, timedelta

import pytest
from conftest import verify_contacts
from httpx import AsyncClient
from sqlalchemy import update

from adify_api.orders.models import Order, OrderStatus

pytestmark = pytest.mark.anyio

OFFER = {
    "category": "website-banners",
    "title": "Your brand on a design journal",
    "description": "A display banner placement on an independent design journal.",
    "price_uah": "3500.00",
    "delivery_days": 5,
    "expiry_date": (datetime.now(UTC).date() + timedelta(days=30)).isoformat(),
    "specs": [{"label": "Dimensions", "value": "728 x 90 px"}],
}
ORDER = {"details": "Homepage banner for two weeks.", "price_uah": "3000"}


async def sign_up(client: AsyncClient, sessionmaker, role: str, email: str, phone: str):
    body = {
        "display_name": f"Test {role} {phone[-2:]}",
        "email": email,
        "phone": phone,
        "role": role,
        "password": "secret123",
    }
    assert (await client.post("/api/v1/accounts", json=body)).status_code == 201
    await verify_contacts(sessionmaker, email)
    tokens = await client.post(
        "/api/v1/auth/sign-in", json={"email": email, "password": "secret123"}
    )
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def stranger(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "other@example.com", "+380673333333")


@pytest.fixture
async def order(client, customer, provider) -> dict:
    listing = (await client.post("/api/v1/listings/offers", json=OFFER, headers=provider)).json()
    chat = (await client.post(f"/api/v1/listings/{listing['id']}/chats", headers=customer)).json()
    response = await client.post(f"/api/v1/chats/{chat['id']}/orders", json=ORDER, headers=provider)
    assert response.status_code == 201
    return response.json()


def link_url(order: dict) -> str:
    return f"/api/v1/orders/{order['id']}/destination-link"


def error_type(response) -> str:
    return response.json()["detail"][0]["type"]


def tracked(order: dict, base: str, fragment: str = "") -> str:
    utm = f"utm_source=adify&utm_medium=website-banners&utm_campaign={order['id']}"
    return f"{base}{utm}{fragment}"


async def test_a_new_order_has_no_destination_link(client: AsyncClient, customer, order):
    assert order["destination_url"] is None
    assert order["tracking_url"] is None


async def test_customer_sets_a_link_and_gets_the_tracking_link(
    client: AsyncClient, customer, order
):
    response = await client.put(
        link_url(order), json={"destination_url": "https://example.com/landing"}, headers=customer
    )

    assert response.status_code == 200
    body = response.json()
    assert body["destination_url"] == "https://example.com/landing"
    assert body["tracking_url"] == tracked(order, "https://example.com/landing?")
    assert body["destination_editable"] is True
    fetched = await client.get(f"/api/v1/orders/{order['id']}", headers=customer)
    assert fetched.json()["tracking_url"] == body["tracking_url"]


async def test_the_provider_sees_the_link_but_cannot_change_it(
    client: AsyncClient, customer, provider, order
):
    await client.put(
        link_url(order), json={"destination_url": "https://example.com/"}, headers=customer
    )

    seen = await client.get(f"/api/v1/orders/{order['id']}", headers=provider)
    attempt = await client.put(
        link_url(order), json={"destination_url": "https://evil.example/"}, headers=provider
    )

    assert seen.json()["tracking_url"] == tracked(order, "https://example.com/?")
    assert seen.json()["destination_editable"] is False
    assert attempt.status_code == 403
    assert error_type(attempt) == "not_order_customer"


async def test_other_parameters_and_the_fragment_are_kept(client: AsyncClient, customer, order):
    response = await client.put(
        link_url(order),
        json={"destination_url": "https://example.com/p?ref=a&q=a%20b&flag#top"},
        headers=customer,
    )

    assert response.json()["tracking_url"] == tracked(
        order, "https://example.com/p?ref=a&q=a%20b&flag&", "#top"
    )


async def test_existing_utm_parameters_are_replaced(client: AsyncClient, customer, order):
    response = await client.put(
        link_url(order),
        json={"destination_url": "https://example.com/p?utm_source=x&ref=a&UTM_Medium=y"},
        headers=customer,
    )

    assert response.json()["tracking_url"] == tracked(order, "https://example.com/p?ref=a&")


async def test_a_link_without_a_path_gets_a_root_path(client: AsyncClient, customer, order):
    response = await client.put(
        link_url(order), json={"destination_url": "https://example.com"}, headers=customer
    )

    assert response.json()["tracking_url"] == tracked(order, "https://example.com/?")


async def test_the_link_is_trimmed_and_the_category_follows_the_order(
    client: AsyncClient, customer, order
):
    response = await client.put(
        link_url(order), json={"destination_url": "  https://example.com/a  "}, headers=customer
    )

    assert response.json()["destination_url"] == "https://example.com/a"
    assert "utm_medium=website-banners" in response.json()["tracking_url"]


@pytest.mark.parametrize(
    ("link", "kind"),
    [
        ("http://example.com/", "destination_not_https"),
        ("ftp://example.com/", "destination_not_https"),
        ("javascript:alert(1)", "destination_not_https"),
        ("example.com/page", "destination_not_https"),
        ("https://", "destination_invalid"),
        ("https:///path", "destination_invalid"),
        ("https://exa mple.com/", "destination_invalid"),
        ("https://example.com/a\nb", "destination_invalid"),
        ("https://user:secret@example.com/", "destination_invalid"),
        ("https://example.com:notaport/", "destination_invalid"),
        ("https://example.com/" + "a" * 2040, "destination_too_long"),
    ],
)
async def test_rejects_links_that_are_not_valid_https_links(
    client: AsyncClient, customer, order, link, kind
):
    response = await client.put(link_url(order), json={"destination_url": link}, headers=customer)

    assert response.status_code == 422
    assert error_type(response) == kind
    assert response.json()["detail"][0]["loc"] == ["body", "destination_url"]
    fetched = await client.get(f"/api/v1/orders/{order['id']}", headers=customer)
    assert fetched.json()["destination_url"] is None


async def test_a_link_of_exactly_2048_characters_is_accepted(client: AsyncClient, customer, order):
    link = "https://example.com/" + "a" * (2048 - len("https://example.com/"))
    assert len(link) == 2048

    response = await client.put(link_url(order), json={"destination_url": link}, headers=customer)

    assert response.status_code == 200
    assert response.json()["destination_url"] == link


@pytest.mark.parametrize("empty", [None, "", "   "])
async def test_the_link_can_be_removed(client: AsyncClient, customer, order, empty):
    await client.put(
        link_url(order), json={"destination_url": "https://example.com/"}, headers=customer
    )

    response = await client.put(link_url(order), json={"destination_url": empty}, headers=customer)

    assert response.status_code == 200
    assert response.json()["destination_url"] is None
    assert response.json()["tracking_url"] is None


async def test_the_body_must_have_only_the_link(client: AsyncClient, customer, order):
    extra = await client.put(
        link_url(order),
        json={"destination_url": "https://example.com/", "tracking_url": "https://x.example/"},
        headers=customer,
    )
    missing = await client.put(link_url(order), json={}, headers=customer)

    assert extra.status_code == 422
    assert missing.status_code == 422


@pytest.mark.parametrize(
    "locked",
    [OrderStatus.DISPUTED, OrderStatus.DONE, OrderStatus.CANCELED, OrderStatus.REJECTED],
)
async def test_the_link_is_frozen_when_the_order_is_locked(
    client: AsyncClient, sessionmaker, customer, order, locked
):
    async with sessionmaker() as session:
        await session.execute(update(Order).values(status=locked))
        await session.commit()

    response = await client.put(
        link_url(order), json={"destination_url": "https://example.com/"}, headers=customer
    )
    fetched = await client.get(f"/api/v1/orders/{order['id']}", headers=customer)

    assert response.status_code == 409
    assert error_type(response) == "destination_locked"
    assert fetched.json()["destination_editable"] is False


@pytest.mark.parametrize(
    "open_status", [OrderStatus.PAID, OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW]
)
async def test_the_link_stays_editable_while_the_order_is_alive(
    client: AsyncClient, sessionmaker, customer, order, open_status
):
    async with sessionmaker() as session:
        await session.execute(update(Order).values(status=open_status))
        await session.commit()

    response = await client.put(
        link_url(order), json={"destination_url": "https://example.com/"}, headers=customer
    )

    assert response.status_code == 200


async def test_only_participants_can_use_the_link(client: AsyncClient, stranger, order):
    response = await client.put(
        link_url(order), json={"destination_url": "https://example.com/"}, headers=stranger
    )

    assert response.status_code == 403
    assert error_type(response) == "not_order_participant"


async def test_the_link_requires_sign_in_and_a_known_order(client: AsyncClient, customer, order):
    anonymous = await client.put(link_url(order), json={"destination_url": None})
    unknown = await client.put(
        "/api/v1/orders/00000000-0000-4000-8000-000000000000/destination-link",
        json={"destination_url": None},
        headers=customer,
    )

    assert anonymous.status_code == 401
    assert unknown.status_code == 404
