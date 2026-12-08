import uuid

import pytest
from sqlalchemy import update
from test_orders import sign_up
from test_start_work import create_order

from adify_api.orders.models import Order, OrderStatus

pytestmark = pytest.mark.anyio


async def test_review_requires_done_order_and_order_participant(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "review.customer@example.com", "+380670000001"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "review.provider@example.com", "+380670000002"
    )
    outsider = await sign_up(
        client, sessionmaker, "customer", "review.outside@example.com", "+380670000003"
    )
    order_id = await create_order(client, customer, provider)

    before_done = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=customer,
        json={"rating": 5, "text": "Excellent work"},
    )
    assert before_done.status_code == 409

    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        assert order is not None
        order.status = OrderStatus.DISPUTED
        await session.commit()

    disputed = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=provider,
        json={"rating": 5},
    )
    assert disputed.status_code == 409

    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        assert order is not None
        order.status = OrderStatus.DONE
        await session.commit()

    by_outsider = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=outsider,
        json={"rating": 5, "text": "Not allowed"},
    )
    published = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=customer,
        json={"rating": 5, "text": "Excellent work"},
    )
    second = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=customer,
        json={"rating": 4, "text": "Edited after publishing"},
    )

    assert by_outsider.status_code == 403
    assert published.status_code == 200
    assert published.json()["rating"] == 5
    assert second.status_code == 409


async def test_provider_review_is_published_on_customer_profile(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "rating.customer@example.com", "+380670000007"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "rating.provider@example.com", "+380670000008"
    )
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        assert order is not None
        order.status = OrderStatus.DONE
        customer_id = order.customer_id
        provider_id = order.provider_id
        await session.commit()

    endpoint = f"/api/v1/orders/{order_id}/reviews"
    for invalid_payload in ({"rating": 0}, {"rating": 6}, {"rating": 5, "text": "x" * 501}):
        rejected = await client.post(endpoint, headers=provider, json=invalid_payload)
        assert rejected.status_code == 422

    published = await client.post(endpoint, headers=provider, json={"rating": 1})
    assert published.status_code == 200
    public = await client.get(f"/api/v1/accounts/{customer_id}/reviews")
    assert public.status_code == 200
    [review] = public.json()
    assert review["id"] == published.json()["id"]
    assert review["author_id"] == str(provider_id)
    assert review["rating"] == 1
    assert review["text"] is None


async def test_public_profile_and_rating_never_expose_contact_details(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "profile.customer@example.com", "+380670000015"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "profile.provider@example.com", "+380670000016"
    )
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        await session.execute(
            update(Order).where(Order.id == uuid.UUID(order_id)).values(status=OrderStatus.DONE)
        )
        await session.commit()

    customer_profile = (await client.get("/api/v1/accounts/me", headers=customer)).json()
    provider_profile = (await client.get("/api/v1/accounts/me", headers=provider)).json()
    customer_id = customer_profile["id"]
    provider_id = provider_profile["id"]
    posted = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=customer,
        json={"rating": 4, "text": "Great collaboration."},
    )
    profile = await client.get(f"/api/v1/accounts/{provider_id}/public")
    slug_profile = await client.get(f"/api/v1/accounts/{provider_profile['public_slug']}/public")
    rating = await client.get(f"/api/v1/accounts/{provider_id}/reviews")

    assert posted.status_code == 200
    assert profile.status_code == 200
    assert profile.json() == {
        "id": provider_id,
        "display_name": provider_profile["display_name"],
        "public_slug": provider_profile["public_slug"],
        "role": "provider",
    }
    assert slug_profile.status_code == 200
    assert slug_profile.json() == profile.json()
    assert "email" not in profile.json()
    assert "phone" not in profile.json()
    assert rating.status_code == 200
    assert rating.json()[0]["author_id"] == customer_id
    assert rating.json()[0]["author_display_name"] == customer_profile["display_name"]
    assert rating.json()[0]["author_public_slug"] == customer_profile["public_slug"]
    assert rating.json()[0]["text"] == "Great collaboration."


async def test_public_profile_slugs_distinguish_accounts_with_the_same_name(client):
    accounts = []
    for suffix in (25, 26):
        response = await client.post(
            "/api/v1/accounts",
            json={
                "display_name": "Shared Name",
                "role": "provider",
                "email": f"shared{suffix}@example.com",
                "phone": f"+3806700000{suffix}",
                "password": "secret123",
            },
        )
        assert response.status_code == 201
        accounts.append(response.json())
    first_account, second_account = accounts
    assert first_account["public_slug"] == "shared-name"
    assert second_account["public_slug"] == "shared-name-2"

    response = await client.get(f"/api/v1/accounts/{second_account['public_slug']}/public")
    assert response.json()["id"] == second_account["id"]
