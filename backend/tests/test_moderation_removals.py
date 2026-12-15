import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update
from test_chats import REQUEST
from test_orders import OFFER, order_body, sign_up
from test_start_work import create_order

from adify_api.accounts.models import Account, AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.chats.messages import ChatMessage
from adify_api.listings.models import Listing
from adify_api.moderation.models import ModerationReport
from adify_api.orders.models import Order, OrderStatus
from adify_api.reviews.models import ParticipantReview

pytestmark = pytest.mark.anyio
MODERATION = "/api/v1/moderation"


@pytest.fixture
async def participants(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "customer@example.com", "+380671005001"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "provider@example.com", "+380671005002"
    )
    return customer, provider


@pytest.fixture
async def moderators(client, sessionmaker):
    moderators = []
    for suffix in (3, 4):
        email = f"moderator{suffix}@example.com"
        headers = await sign_up(client, sessionmaker, "customer", email, f"+38067100500{suffix}")
        async with sessionmaker() as session:
            moderator_id = await session.scalar(
                update(Account)
                .where(Account.email == email)
                .values(role=AccountRole.MODERATOR)
                .returning(Account.id)
            )
            await session.commit()
        moderators.append((headers, moderator_id))
    return moderators


async def test_listing_removal_hides_content_but_preserves_orders_chats_reports_and_audit(
    client, sessionmaker, participants, moderators
):
    customer, provider = participants
    (moderator, moderator_id), (other_moderator, _) = moderators
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        listing_id, chat_id, owner_id = order.listing_id, order.chat_id, order.provider_id

    listing = f"/api/v1/listings/{listing_id}"
    removal = f"{MODERATION}/listings/{listing_id}"
    chat = f"/api/v1/chats/{chat_id}"
    assert (
        await client.post(
            f"{chat}/messages", headers=customer, json={"text": "Existing chat history"}
        )
    ).status_code == 201
    for target_id in (listing_id, owner_id):
        report = await client.post(
            "/api/v1/reports",
            headers=customer,
            json={
                "target_type": "listing" if target_id == listing_id else "account",
                "target_id": str(target_id),
                "reason": "spam",
                "description": "Please review.",
            },
        )
        assert report.status_code == 201

    assert (await client.delete(removal)).status_code == 401
    assert (await client.delete(removal, headers=provider)).status_code == 403
    assert (await client.get(f"{removal}/reports", headers=customer)).status_code == 403
    assert (await client.delete(removal, headers=moderator)).status_code == 204
    assert (await client.delete(removal, headers=other_moderator)).status_code == 204
    assert (await client.get(listing)).status_code == 404
    assert (
        await client.get(f"/api/v1/listings/mine/{listing_id}", headers=provider)
    ).status_code == 404
    assert (await client.post(f"{listing}/resume", headers=provider)).status_code == 404
    assert (await client.delete(listing, headers=provider)).status_code == 404
    assert (await client.post(f"{listing}/chats", headers=customer)).status_code == 404
    for filters in ({}, {"q": OFFER["title"]}, {"owner_id": str(owner_id)}):
        visible = await client.get("/api/v1/listings", params=filters)
        assert visible.json()["total"] == 0

    rejected = await client.post(f"{chat}/orders", headers=provider, json=order_body())
    assert rejected.status_code == 409
    assert rejected.json()["detail"][0]["type"] == "listing_deleted"
    assert (await client.get(f"/api/v1/orders/{order_id}", headers=customer)).status_code == 200
    history = await client.get(chat, headers=provider)
    assert history.json()["messages"][0]["text"] == "Existing chat history"
    reports = await client.get(f"{removal}/reports", headers=other_moderator)
    [report] = reports.json()
    assert report["target_id"] == str(listing_id)
    assert OFFER["title"] in report["target_text"]

    async with sessionmaker() as session:
        retained = await session.get(Listing, listing_id)
        assert retained.description == OFFER["description"]
        assert retained.deleted_at == retained.moderated_at
        [entry] = (
            await session.scalars(
                select(AuditEntry).where(AuditEntry.action == "moderation.listing_removed")
            )
        ).all()
        assert (entry.actor_id, entry.target_type, entry.target_id) == (
            moderator_id,
            "listing",
            str(listing_id),
        )


async def test_listing_without_orders_is_retained_on_moderator_removal(
    client, sessionmaker, participants, moderators
):
    _, provider = participants
    _, (moderator, moderator_id) = moderators
    response = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    listing_id = uuid.UUID(response.json()["id"])
    removal = f"{MODERATION}/listings/{listing_id}"
    assert (await client.delete(removal, headers=moderator)).status_code == 204
    async with sessionmaker() as session:
        retained = await session.get(Listing, listing_id)
        assert retained.deleted_at is not None
        entry = await session.scalar(
            select(AuditEntry).where(AuditEntry.action == "moderation.listing_removed")
        )
        assert entry.actor_id == moderator_id


async def test_single_and_bulk_review_removals_preserve_published_content_and_uniqueness(
    client, sessionmaker, participants, moderators
):
    customer, provider = participants
    (first, first_id), (second, second_id) = moderators
    order_ids = [await create_order(client, customer, provider) for _ in range(2)]
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_ids[0]))
        profile_ids = [order.provider_id, order.customer_id]
        await session.execute(update(Order).values(status=OrderStatus.DONE))
        await session.commit()

    published = []
    for order_id, author, rating in (
        (order_ids[0], customer, 1),
        (order_ids[0], provider, 3),
        (order_ids[1], customer, 5),
    ):
        review = await client.post(
            f"/api/v1/orders/{order_id}/reviews",
            headers=author,
            json={"rating": rating, "text": "Published review"},
        )
        assert review.status_code == 200
        published.append(review.json()["id"])
    removed, other_target, same_target = published
    provider_reviews, customer_reviews = [f"/api/v1/accounts/{pid}/reviews" for pid in profile_ids]
    assert len((await client.get(provider_reviews)).json()) == 2

    path = f"{MODERATION}/reviews/remove"
    assert (
        await client.post(path, headers=customer, json={"review_ids": [removed]})
    ).status_code == 403
    assert (
        await client.post(path, headers=first, json={"review_ids": [removed], "rating": 5})
    ).status_code == 422
    single = await client.post(path, headers=first, json={"review_ids": [removed]})
    assert single.json() == {"removed_ids": [removed], "skipped_ids": []}
    assert [review["rating"] for review in (await client.get(provider_reviews)).json()] == [5]

    bulk = await client.post(
        path,
        headers=second,
        json={"review_ids": [removed, other_target, same_target, same_target]},
    )
    assert bulk.json() == {"removed_ids": [other_target, same_target], "skipped_ids": [removed]}
    for profile in (provider_reviews, customer_reviews):
        assert (await client.get(profile)).json() == []
    duplicate = await client.post(
        f"/api/v1/orders/{order_ids[0]}/reviews", headers=customer, json={"rating": 4}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"][0]["type"] == "review_already_exists"

    async with sessionmaker() as session:
        reviews = (await session.scalars(select(ParticipantReview))).all()
        assert sorted(review.rating for review in reviews) == [1, 3, 5]
        assert all(review.deleted_at and review.text == "Published review" for review in reviews)
        entries = (
            await session.scalars(
                select(AuditEntry).where(AuditEntry.action == "moderation.review_removed")
            )
        ).all()
        assert {entry.target_id: entry.actor_id for entry in entries} == {
            removed: first_id,
            other_target: second_id,
            same_target: second_id,
        }
        assert {entry.target_type for entry in entries} == {"review"}


async def submit_report(client, headers, target_type, target_id, reason="spam"):
    response = await client.post(
        "/api/v1/reports",
        headers=headers,
        json={
            "target_type": target_type,
            "target_id": str(target_id),
            "reason": reason,
            "description": "Full description of the reported issue.",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_report_queue_filters_paginates_and_keeps_reports_after_removal(
    client, sessionmaker, participants, moderators
):
    customer, provider = participants
    (moderator, _), _ = moderators
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    listing_id = listing.json()["id"]
    owner = (await client.get("/api/v1/accounts/me", headers=provider)).json()
    older = await submit_report(client, customer, "listing", listing_id)
    newer = await submit_report(client, customer, "listing", listing_id, reason="fraud")
    account_report = await submit_report(client, customer, "account", owner["id"])
    async with sessionmaker() as session:
        for day, report_id in enumerate((older, newer, account_report), start=1):
            report = await session.get(ModerationReport, uuid.UUID(report_id))
            report.created_at = datetime(2026, 1, day, tzinfo=UTC)
        await session.commit()

    queue = f"{MODERATION}/reports/queue"
    assert (await client.get(queue, headers=customer)).status_code == 403
    all_reports = await client.get(queue, headers=moderator)
    assert all_reports.status_code == 200, all_reports.text
    assert [row["id"] for row in all_reports.json()["items"]] == [account_report, newer, older]
    params = {"target_type": "listing", "target_id": listing_id, "limit": 1, "offset": 1}
    second_page = (await client.get(queue, headers=moderator, params=params)).json()
    assert second_page["total"] == 2
    assert second_page["items"][0]["id"] == older
    filtered = await client.get(
        queue, headers=moderator, params={"status": "open", "reason": "fraud"}
    )
    assert [row["id"] for row in filtered.json()["items"]] == [newer]

    detail = f"{MODERATION}/reports/{newer}"
    assert (await client.get(detail, headers=customer)).status_code == 403
    assert (await client.get(f"{detail}/chat", headers=moderator)).status_code == 404
    entry = (await client.get(detail, headers=moderator)).json()
    assert entry["target_title"] == OFFER["title"]
    assert entry["reported_user"]["id"] == owner["id"]
    assert entry["reporter"]["role"] == "customer"
    assert "email" not in entry["reported_user"]
    assert "phone" not in entry["reporter"]

    assert (
        await client.delete(f"{MODERATION}/listings/{listing_id}", headers=moderator)
    ).status_code == 204
    removed = await client.get(queue, headers=moderator, params={"target_id": listing_id})
    assert [row["id"] for row in removed.json()["items"]] == [newer, older]
    assert all(row["target_removed"] for row in removed.json()["items"])
    entry = (await client.get(detail, headers=moderator)).json()
    assert entry["status"] == "open"
    assert entry["reported_user"]["id"] == owner["id"]
    assert entry["description"] == "Full description of the reported issue."

    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    listing_id = listing.json()["id"]
    hard_removed = await submit_report(client, customer, "listing", listing_id)
    assert (
        await client.delete(f"/api/v1/listings/{listing_id}", headers=provider)
    ).status_code == 200
    entry = (await client.get(f"{MODERATION}/reports/{hard_removed}", headers=moderator)).json()
    assert entry["target_removed"] is True
    assert entry["reported_user"]["id"] == owner["id"]
    assert entry["target_title"] == OFFER["title"]


async def test_report_workflow_closes_reports_and_preserves_dismissal_reason(
    client, participants, moderators
):
    customer, provider = participants
    (first, _), (second, _) = moderators
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    listing_id = listing.json()["id"]
    report_id = await submit_report(client, customer, "listing", listing_id)
    other_id = await submit_report(client, customer, "listing", listing_id)
    detail = f"{MODERATION}/reports/{report_id}"
    action = f"{detail}/status"
    other_action = f"{MODERATION}/reports/{other_id}/status"
    reason = "The listing does not violate the rules."

    assert (
        await client.patch(action, headers=customer, json={"status": "in_review"})
    ).status_code == 403
    details = "The listing was removed for violating the rules."
    for decision in (
        {"status": "resolved", "resolution_details": details},
        {"status": "dismissed", "reason": reason},
    ):
        assert (await client.patch(action, headers=first, json=decision)).status_code == 409
    for invalid in (
        {"status": "dismissed"},
        {"status": "dismissed", "reason": "   "},
        {"status": "dismissed", "reason": "x" * 2001},
        {"status": "in_review", "reason": reason},
    ):
        assert (await client.patch(action, headers=first, json=invalid)).status_code == 422
    assert (
        await client.patch(action, headers=first, json={"status": "in_review"})
    ).status_code == 204
    queue = f"{MODERATION}/reports/queue"
    response = await client.get(queue, headers=second, params={"status": "in_review"})
    assert [report["id"] for report in response.json()["items"]] == [report_id]
    assert (
        await client.patch(
            action, headers=second, json={"status": "dismissed", "reason": f"  {reason}  "}
        )
    ).status_code == 204
    assert (
        await client.patch(
            action, headers=first, json={"status": "dismissed", "reason": "Changed decision."}
        )
    ).status_code == 409
    assert (
        await client.patch(
            f"{MODERATION}/reports/{uuid.uuid4()}/status",
            headers=first,
            json={"status": "in_review"},
        )
    ).status_code == 404
    assert (await client.get(f"/api/v1/listings/{listing_id}")).status_code == 200

    for status, expected in (("open", other_id), ("dismissed", report_id)):
        response = await client.get(queue, headers=second, params={"status": status})
        assert [report["id"] for report in response.json()["items"]] == [expected]
    dismissed = (await client.get(detail, headers=second)).json()
    assert dismissed["status"] == "dismissed"
    assert dismissed["dismissal_reason"] == reason
    assert dismissed["resolution_details"] is None
    assert dismissed["target_removed"] is False

    assert (
        await client.patch(other_action, headers=first, json={"status": "in_review"})
    ).status_code == 204
    assert (
        await client.delete(f"{MODERATION}/listings/{listing_id}", headers=second)
    ).status_code == 204
    for invalid in (
        {"status": "resolved"},
        {"status": "resolved", "resolution_details": ""},
        {"status": "resolved", "resolution_details": "   "},
        {"status": "resolved", "resolution_details": "x" * 2001},
        {"status": "dismissed", "reason": reason, "resolution_details": details},
    ):
        assert (await client.patch(other_action, headers=second, json=invalid)).status_code == 422
    assert (
        await client.patch(
            other_action,
            headers=second,
            json={"status": "resolved", "resolution_details": f"  {details}  "},
        )
    ).status_code == 204
    assert (
        await client.patch(other_action, headers=first, json={"status": "in_review"})
    ).status_code == 409
    dismissed = (await client.get(detail, headers=second)).json()
    assert dismissed["status"] == "dismissed"
    assert dismissed["dismissal_reason"] == reason
    assert dismissed["target_removed"] is True
    response = await client.get(queue, headers=first, params={"status": "resolved"})
    assert [report["id"] for report in response.json()["items"]] == [other_id]
    resolved = (await client.get(f"{MODERATION}/reports/{other_id}", headers=first)).json()
    assert resolved["resolution_details"] == details
    assert resolved["dismissal_reason"] is None


async def test_reported_chat_access_is_scoped_and_read_only(
    client, sessionmaker, participants, moderators
):
    customer, provider = participants
    (moderator, _), _ = moderators
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        chat_id, listing_id, customer_id = order.chat_id, order.listing_id, order.customer_id
    chat = f"/api/v1/chats/{chat_id}"
    assert (
        await client.post(
            f"{chat}/messages", headers=customer, json={"text": "Conversation context"}
        )
    ).status_code == 201
    message = await client.post(
        f"{chat}/messages/with-attachments",
        headers=provider,
        data={"text": "Reported message"},
        files={"files": ("notes.txt", b"Evidence text", "text/plain")},
    )
    assert message.status_code == 201, message.text
    message_id = message.json()["id"]
    attachment_id = message.json()["attachments"][0]["id"]
    report_id = await submit_report(client, customer, "message", message_id)
    report_chat = f"{MODERATION}/reports/{report_id}/chat"
    assert (await client.get(chat, headers=moderator)).status_code == 403
    assert (await client.get(report_chat, headers=customer)).status_code == 403
    assert (
        await client.get(f"{MODERATION}/reports/{chat_id}/chat", headers=moderator)
    ).status_code == 404
    evidence = await client.get(report_chat, headers=moderator)
    assert evidence.status_code == 200, evidence.text
    assert evidence.json()["reported_message_id"] == message_id
    assert [message["text"] for message in evidence.json()["messages"]] == [
        "Conversation context",
        "Reported message",
    ]
    assert (
        await client.get(f"{report_chat}/attachments/{attachment_id}", headers=moderator)
    ).content == b"Evidence text"
    assert (
        await client.get(f"{chat}/attachments/{attachment_id}", headers=moderator)
    ).status_code == 403

    async with sessionmaker() as session:
        reported_message = await session.get(ChatMessage, uuid.UUID(message_id))
        assert reported_message.read_at is None
        account = await session.get(Account, customer_id)
        account.role = AccountRole.MODERATOR
        await session.commit()

    # A token from an account that used to be a participant cannot bypass the role guard.
    for path, body in (
        (f"/api/v1/listings/{listing_id}/chats", None),
        ("/api/v1/listings/requests", REQUEST),
        ("/api/v1/listings/offers", OFFER),
        (f"{chat}/messages", {"text": "New message"}),
        (f"{chat}/read", {"message_ids": [message_id]}),
        (f"{chat}/orders", order_body()),
        (f"/api/v1/orders/{order_id}/payment", None),
        (f"/api/v1/orders/{order_id}/reviews", {"rating": 4}),
        (
            "/api/v1/reports",
            {
                "target_type": "message",
                "target_id": message_id,
                "reason": "spam",
                "description": "An ordinary user report.",
            },
        ),
    ):
        blocked = await client.post(path, headers=customer, json=body)
        assert blocked.status_code == 403, (path, blocked.text)
        assert blocked.json()["detail"][0]["type"] == "role_not_allowed"
