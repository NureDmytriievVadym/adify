"""ADY-039: moderator and administrator actions are audited, and only administrators read it."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update
from test_orders import OFFER, sign_up
from test_platform_settings import staff
from test_start_work import create_order

from adify_api.accounts.models import Account, AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.orders.models import Order, OrderStatus

pytestmark = pytest.mark.anyio

AUDIT = "/api/v1/admin/audit-log"
SETTINGS = "/api/v1/admin/settings"
MODERATION = "/api/v1/moderation"


@pytest.fixture
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def participants(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "participant.customer@example.com", "+380671000001"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "participant.provider@example.com", "+380671000002"
    )
    return customer, provider


@pytest.fixture
async def moderators(client, sessionmaker):
    created = []
    for suffix in (3, 4):
        email = f"moderator{suffix}@example.com"
        headers = await sign_up(client, sessionmaker, "customer", email, f"+38067100000{suffix}")
        async with sessionmaker() as session:
            moderator_id = await session.scalar(
                update(Account)
                .where(Account.email == email)
                .values(role=AccountRole.MODERATOR)
                .returning(Account.id)
            )
            await session.commit()
        created.append((headers, moderator_id))
    return created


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


async def completed_order_with_review(client, sessionmaker, customer, provider) -> str:
    order_id = await create_order(client, customer, provider)
    async with sessionmaker() as session:
        order = await session.get(Order, uuid.UUID(order_id))
        order.status = OrderStatus.DONE
        await session.commit()
    review = await client.post(
        f"/api/v1/orders/{order_id}/reviews",
        headers=customer,
        json={"rating": 4, "text": "A review to remove."},
    )
    assert review.status_code == 200, review.text
    return review.json()["id"]


async def test_moderator_removal_is_audited_and_visible_to_an_administrator(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    (moderator, moderator_id), _ = moderators
    review_id = await completed_order_with_review(client, sessionmaker, customer, provider)

    assert (
        await client.post(
            f"{MODERATION}/reviews/remove", headers=moderator, json={"review_ids": [review_id]}
        )
    ).status_code == 200

    response = await client.get(AUDIT, headers=admin)
    assert response.status_code == 200, response.text
    page = response.json()
    entry = next(item for item in page["items"] if item["target_id"] == review_id)
    assert entry["action"] == "moderation.review_removed"
    assert entry["target_type"] == "review"
    assert entry["actor"] == {
        "id": str(moderator_id),
        "display_name": "Test customer 03",
        "role": "moderator",
    }
    assert entry["details"]["old"] == "published"
    assert entry["details"]["new"] == "removed"
    assert entry["details"]["rating"] == 4
    assert datetime.fromisoformat(entry["created_at"]).tzinfo is not None


async def test_report_status_changes_are_audited(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    (moderator, _), _ = moderators
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    report_id = await submit_report(client, customer, "listing", listing.json()["id"])

    assert (
        await client.patch(
            f"{MODERATION}/reports/{report_id}/status",
            headers=moderator,
            json={"status": "in_review"},
        )
    ).status_code == 204
    assert (
        await client.patch(
            f"{MODERATION}/reports/{report_id}/status",
            headers=moderator,
            json={"status": "dismissed", "reason": "No rule was broken."},
        )
    ).status_code == 204

    entries = (
        await client.get(
            AUDIT, headers=admin, params={"action": "moderation.report_status_changed"}
        )
    ).json()
    assert entries["total"] == 2
    newest, oldest = entries["items"]
    assert newest["target_id"] == report_id
    assert newest["details"] == {
        "old": "in_review",
        "new": "dismissed",
        "reason": "No rule was broken.",
    }
    assert oldest["details"] == {"old": "open", "new": "in_review"}


async def test_settings_changes_show_old_and_new_values(client, admin):
    response = await client.patch(SETTINGS, headers=admin, json={"commission_percent": "12.5"})
    assert response.status_code == 200

    entries = (
        await client.get(AUDIT, headers=admin, params={"action": "platform_setting.changed"})
    ).json()
    [entry] = entries["items"]
    assert entry["target_type"] == "platform_setting"
    assert entry["target_id"] == "commission_percent"
    assert entry["details"] == {"old": "10.00", "new": "12.50"}
    assert entry["actor"]["role"] == "administrator"


async def test_only_administrators_can_read_the_audit_log(client, customer, provider, moderators):
    (moderator, _), _ = moderators
    assert (await client.get(AUDIT)).status_code == 401
    for headers in (customer, provider, moderator):
        response = await client.get(AUDIT, headers=headers)
        assert response.status_code == 403
        assert response.json()["detail"][0]["type"] == "administrator_required"


async def test_an_administrator_can_perform_moderator_actions(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    review_id = await completed_order_with_review(client, sessionmaker, customer, provider)
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)

    assert (
        await client.post(
            f"{MODERATION}/reviews/remove", headers=admin, json={"review_ids": [review_id]}
        )
    ).status_code == 200
    assert (
        await client.delete(f"{MODERATION}/listings/{listing.json()['id']}", headers=admin)
    ).status_code == 204

    entries = (await client.get(AUDIT, headers=admin)).json()["items"]
    actions = {entry["action"] for entry in entries}
    assert {"moderation.review_removed", "moderation.listing_removed"} <= actions
    assert all(entry["actor"]["role"] == "administrator" for entry in entries)


async def test_two_moderators_can_perform_the_same_actions(
    client, sessionmaker, participants, moderators
):
    customer, provider = participants
    (first, first_id), (second, second_id) = moderators
    review_ids = [
        await completed_order_with_review(client, sessionmaker, customer, provider)
        for _ in range(2)
    ]

    for headers, review_id in zip((first, second), review_ids, strict=True):
        assert (
            await client.post(
                f"{MODERATION}/reviews/remove", headers=headers, json={"review_ids": [review_id]}
            )
        ).status_code == 200

    async with sessionmaker() as session:
        entries = (
            await session.scalars(
                select(AuditEntry)
                .where(AuditEntry.action == "moderation.review_removed")
                .order_by(AuditEntry.target_id)
            )
        ).all()
    assert {entry.target_id: entry.actor_id for entry in entries} == {
        review_ids[0]: first_id,
        review_ids[1]: second_id,
    }


async def test_the_audit_log_paginates_and_filters(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    (moderator, moderator_id), _ = moderators
    for _ in range(3):
        review_id = await completed_order_with_review(client, sessionmaker, customer, provider)
        assert (
            await client.post(
                f"{MODERATION}/reviews/remove",
                headers=moderator,
                json={"review_ids": [review_id]},
            )
        ).status_code == 200

    first = (await client.get(AUDIT, headers=admin, params={"limit": 2})).json()
    second = (await client.get(AUDIT, headers=admin, params={"limit": 2, "offset": 2})).json()
    assert first["total"] == second["total"] == 3
    assert len(first["items"]) == 2
    assert len(second["items"]) == 1
    assert {item["id"] for item in first["items"]}.isdisjoint(
        item["id"] for item in second["items"]
    )

    by_actor = (
        await client.get(AUDIT, headers=admin, params={"actor_id": str(moderator_id)})
    ).json()
    assert by_actor["total"] == 3
    by_target = (await client.get(AUDIT, headers=admin, params={"target_type": "review"})).json()
    assert by_target["total"] == 3
    none = (await client.get(AUDIT, headers=admin, params={"action": "no.such.action"})).json()
    assert none == {"items": [], "total": 0}


async def test_audit_entries_are_kept_when_the_actor_is_deactivated(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    (moderator, moderator_id), _ = moderators
    review_id = await completed_order_with_review(client, sessionmaker, customer, provider)
    assert (
        await client.post(
            f"{MODERATION}/reviews/remove", headers=moderator, json={"review_ids": [review_id]}
        )
    ).status_code == 200
    async with sessionmaker() as session:
        await session.execute(
            update(Account)
            .where(Account.id == moderator_id)
            .values(status="suspended", deactivated_at=datetime.now(UTC))
        )
        await session.commit()

    entries = (await client.get(AUDIT, headers=admin)).json()["items"]
    assert any(entry["target_id"] == review_id for entry in entries)


async def test_removal_of_a_missing_review_leaves_no_audit_entry(
    client, sessionmaker, admin, participants, moderators
):
    customer, provider = participants
    (moderator, _), _ = moderators
    await completed_order_with_review(client, sessionmaker, customer, provider)
    missing = str(uuid.uuid4())
    response = await client.post(
        f"{MODERATION}/reviews/remove", headers=moderator, json={"review_ids": [missing]}
    )
    assert response.json() == {"removed_ids": [], "skipped_ids": [missing]}
    assert (await client.get(AUDIT, headers=admin)).json()["total"] == 0
