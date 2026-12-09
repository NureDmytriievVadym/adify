import uuid

import pytest
from sqlalchemy import select, update
from test_chats import OFFER, sign_up
from test_start_work import create_order

from adify_api.accounts.models import Account, AccountRole
from adify_api.moderation.models import ModerationReport
from adify_api.orders.models import Order, OrderStatus

pytestmark = pytest.mark.anyio
REPORTS = "/api/v1/reports"
QUEUE = "/api/v1/moderation/reports"


@pytest.fixture
async def participants(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "reporter@example.com", "+380671000001"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "subject@example.com", "+380671000002"
    )
    return customer, provider


async def test_listing_owner_cannot_report_their_own_listing(client, sessionmaker, participants):
    _, provider = participants
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    assert listing.status_code == 201
    report = await client.post(
        REPORTS,
        headers=provider,
        json={
            "target_type": "listing",
            "target_id": listing.json()["id"],
            "reason": "other",
            "description": "Attempt to report my own listing.",
        },
    )
    assert report.status_code == 403
    assert report.json()["detail"][0]["type"] == "own_listing"
    async with sessionmaker() as session:
        assert await session.scalar(select(ModerationReport)) is None


async def test_all_report_targets_are_saved_and_enter_the_moderation_queue(
    client, sessionmaker, participants
):
    customer, provider = participants
    moderator = await sign_up(
        client, sessionmaker, "customer", "moderator@example.com", "+380671000003"
    )
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        order.status = OrderStatus.DONE
        listing_id = str(order.listing_id)
        customer_id = str(order.customer_id)
        provider_id = str(order.provider_id)
        await session.execute(
            update(Account)
            .where(Account.email == "moderator@example.com")
            .values(role=AccountRole.MODERATOR)
        )
        await session.commit()
    chat = await client.post(f"/api/v1/listings/{listing_id}/chats", headers=customer)
    assert chat.status_code in (200, 201)
    message = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/messages",
        headers=provider,
        json={"text": "  Private payment request  "},
    )
    assert message.status_code == 201
    review = await client.post(
        f"/api/v1/orders/{order_id}/reviews", headers=provider, json={"rating": 2}
    )
    assert review.status_code == 200

    for kind, target_id in (("review", review.json()["id"]), ("account", provider_id)):
        own_report = await client.post(
            REPORTS,
            headers=provider,
            json={
                "target_type": kind,
                "target_id": target_id,
                "reason": "other",
                "description": "Attempt to report my own content.",
            },
        )
        assert own_report.status_code == 403
        assert own_report.json()["detail"][0]["type"] == f"own_{kind}"
    async with sessionmaker() as session:
        assert await session.scalar(select(ModerationReport)) is None

    targets = {
        "listing": (listing_id, "spam"),
        "message": (message.json()["id"], "harassment"),
        "review": (review.json()["id"], "other"),
        "account": (provider_id, "fraud"),
    }
    for kind, (target_id, reason) in targets.items():
        response = await client.post(
            REPORTS,
            headers=customer,
            json={
                "target_type": kind,
                "target_id": target_id,
                "reason": reason,
                "description": "  Please investigate  ",
            },
        )
        assert response.status_code == 201, response.text
        assert response.json()["status"] == "open"
        async with sessionmaker() as session:
            report = await session.get(ModerationReport, uuid.UUID(response.json()["id"]))
            assert str(report.author_id) == customer_id
            assert str(report.target_id) == target_id
            assert report.status == "open"

    assert (await client.get(QUEUE)).status_code == 401
    assert (await client.get(QUEUE, headers=customer)).status_code == 403
    queue = await client.get(QUEUE, headers=moderator)
    assert queue.status_code == 200, queue.text
    rows = {row["target_type"]: row for row in queue.json()}
    assert set(rows) == targets.keys()
    for kind, (target_id, reason) in targets.items():
        assert rows[kind]["target_id"] == target_id
        assert rows[kind]["reason"] == reason
        assert rows[kind]["description"] == "Please investigate"
        assert rows[kind]["author_id"] == customer_id
    assert rows["message"]["target_text"] == "Private payment request"
    assert rows["review"]["target_text"] is None


async def test_private_message_reports_and_payload_validation(client, sessionmaker, participants):
    customer, provider = participants
    stranger = await sign_up(
        client, sessionmaker, "customer", "stranger@example.com", "+380671000004"
    )
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    assert listing.status_code == 201
    chat = await client.post(f"/api/v1/listings/{listing.json()['id']}/chats", headers=customer)
    chat_path = f"/api/v1/chats/{chat.json()['id']}"
    message_path = f"{chat_path}/messages"
    assert (
        await client.post(message_path, headers=stranger, json={"text": "Unwanted"})
    ).status_code == 403
    assert (
        await client.post(message_path, headers=provider, json={"text": " "})
    ).status_code == 422
    posted = await client.post(message_path, headers=provider, json={"text": "Private"})
    assert posted.status_code == 201
    assert (await client.get(chat_path, headers=customer)).json()["messages"][0]["id"] == (
        posted.json()["id"]
    )
    assert (await client.get(chat_path, headers=stranger)).status_code == 403

    payload = {
        "target_type": "message",
        "target_id": posted.json()["id"],
        "reason": "fraud",
        "description": "Suspicious payment request.",
    }
    assert (await client.post(REPORTS, json=payload)).status_code == 401
    assert (await client.post(REPORTS, headers=stranger, json=payload)).status_code == 404
    own_report = await client.post(REPORTS, headers=provider, json=payload)
    assert own_report.status_code == 403
    assert own_report.json()["detail"][0]["type"] == "own_message"
    for fields, expected in [
        ({"target_id": str(uuid.uuid4())}, 404),
        ({"reason": "unknown"}, 422),
        ({"description": "   "}, 422),
        ({"description": "x" * 2001}, 422),
        ({"author_id": str(uuid.uuid4())}, 422),
        ({"status": "closed"}, 422),
    ]:
        response = await client.post(REPORTS, headers=customer, json=payload | fields)
        assert response.status_code == expected, response.text
    async with sessionmaker() as session:
        assert await session.scalar(select(ModerationReport)) is None
