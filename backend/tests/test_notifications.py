"""ADY-044 (COM-003, FR-023, FR-089, FR-102): in-app and email notifications."""

import uuid
from datetime import UTC, datetime
from email.message import EmailMessage

import pytest
from conftest import verify_contacts
from httpx import AsyncClient
from sqlalchemy import select

from adify_api.accounts.models import Account
from adify_api.core import mail
from adify_api.notifications import service

pytestmark = pytest.mark.anyio


async def sign_up(client: AsyncClient, sessionmaker, email: str, phone: str, name: str):
    body = {
        "display_name": name,
        "email": email,
        "phone": phone,
        "role": "customer",
        "password": "secret123",
    }
    assert (await client.post("/api/v1/accounts", json=body)).status_code == 201
    await verify_contacts(sessionmaker, email)
    tokens = await client.post(
        "/api/v1/auth/sign-in", json={"email": email, "password": "secret123"}
    )
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


@pytest.fixture
async def olena(client, sessionmaker):
    return await sign_up(client, sessionmaker, "olena@example.com", "+380671111111", "Olena")


@pytest.fixture
async def taras(client, sessionmaker):
    return await sign_up(client, sessionmaker, "taras@example.com", "+380672222222", "Taras")


async def account(sessionmaker, email: str) -> Account:
    async with sessionmaker() as session:
        return await session.scalar(select(Account).where(Account.email == email))


async def notifications(client: AsyncClient, headers) -> list[dict]:
    response = await client.get("/api/v1/notifications", headers=headers)
    assert response.status_code == 200
    return response.json()


async def test_a_notification_is_recorded_and_emailed(
    client, sessionmaker, olena, taras, outbox: list[EmailMessage]
):
    recipient = await account(sessionmaker, "olena@example.com")
    outbox.clear()

    async with sessionmaker() as session:
        await service.notify(
            session, recipient, "listings_expired", "Hello", "Something happened.", "/orders/x"
        )

    [item] = await notifications(client, olena)
    assert (item["title"], item["body"], item["link"]) == (
        "Hello",
        "Something happened.",
        "/orders/x",
    )
    assert item["email_status"] == "sent"
    [message] = outbox
    assert message["To"] == "olena@example.com"
    assert message["Subject"] == "Adify: Hello"
    assert "Something happened." in message.get_content()
    assert "/orders/x" in message.get_content()
    assert await notifications(client, taras) == []


async def test_a_failed_email_still_leaves_the_notification(
    client, sessionmaker, olena, monkeypatch
):
    def broken(message):
        raise OSError("smtp is down")

    monkeypatch.setattr(mail, "_send", broken)
    recipient = await account(sessionmaker, "olena@example.com")

    async with sessionmaker() as session:
        await service.notify(session, recipient, "report_resolved", "Title", "Body")

    [item] = await notifications(client, olena)
    assert item["email_status"] == "failed"


async def test_the_newest_notification_comes_first(client, sessionmaker, olena):
    recipient = await account(sessionmaker, "olena@example.com")
    async with sessionmaker() as session:
        for title in ("First", "Second", "Third"):
            await service.notify(session, recipient, "report_resolved", title, "Body")

    assert [item["title"] for item in await notifications(client, olena)] == [
        "Third",
        "Second",
        "First",
    ]


async def test_a_dispute_notifies_the_other_participant(
    client, sessionmaker, olena, taras, outbox: list[EmailMessage]
):
    opener = await account(sessionmaker, "taras@example.com")
    other = await account(sessionmaker, "olena@example.com")
    order_id = uuid.uuid4()
    outbox.clear()

    async with sessionmaker() as session:
        await service.notify_dispute_opened(
            session,
            order_id=order_id,
            order_title="Homepage banner",
            opened_by=opener,
            other=other,
            answer_by=datetime(2026, 12, 15, 12, 30, tzinfo=UTC),
        )

    [item] = await notifications(client, olena)
    assert item["kind"] == "dispute_opened"
    assert item["title"] == "A dispute was opened on your order"
    assert "Taras opened a dispute on the order “Homepage banner”" in item["body"]
    assert "by December 15, 2026, 14:30 Kyiv time" in item["body"]
    assert item["link"] == f"/orders/{order_id}"
    assert [message["To"] for message in outbox] == ["olena@example.com"]
    assert await notifications(client, taras) == []


@pytest.mark.parametrize(
    ("outcome", "title", "phrase"),
    [
        ("resolved", "Your report was resolved", "took action"),
        ("dismissed", "Your report was dismissed", "found no violation"),
    ],
)
async def test_a_report_outcome_notifies_the_reporter(
    client, sessionmaker, olena, outbox, outcome, title, phrase
):
    reporter = await account(sessionmaker, "olena@example.com")
    outbox.clear()

    async with sessionmaker() as session:
        await service.notify_report_outcome(
            session, reporter=reporter, outcome=outcome, subject="the listing “Cheap followers”"
        )

    [item] = await notifications(client, olena)
    assert item["kind"] == f"report_{outcome}"
    assert item["title"] == title
    assert "the listing “Cheap followers”" in item["body"] and phrase in item["body"]
    assert outbox[-1]["Subject"] == f"Adify: {title}"


async def test_one_expired_listing_links_to_that_listing(client, sessionmaker, olena):
    owner = await account(sessionmaker, "olena@example.com")
    listing_id = uuid.uuid4()

    async with sessionmaker() as session:
        await service.notify_listings_expired(session, owner, [(listing_id, "Banner slot")])

    [item] = await notifications(client, olena)
    assert item["title"] == "Your listing has expired"
    assert "- Banner slot" in item["body"]
    assert item["link"] == f"/listings/{listing_id}"


async def test_notifications_need_sign_in(client):
    assert (await client.get("/api/v1/notifications")).status_code == 401
