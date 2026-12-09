"""ADY-038: moderators warn, suspend, or ban an account (FR-067, FR-068, FR-104)."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from test_orders import error_type, sign_up
from test_platform_settings import staff

from adify_api.accounts.models import AccountRole
from adify_api.auth import service as auth
from adify_api.auth.models import RefreshToken

pytestmark = pytest.mark.anyio

MISSING = "00000000-0000-4000-8000-000000000000"
EMAIL = "provider@example.com"
PHONE = "+380672222222"


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", EMAIL, PHONE)


@pytest.fixture
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )


@pytest.fixture
async def other_moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator2@example.com", "+380679990003"
    )


@pytest.fixture
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


async def account_id(client: AsyncClient, headers) -> str:
    return (await client.get("/api/v1/accounts/me", headers=headers)).json()["id"]


async def act(client: AsyncClient, headers, account: str, action: str, reason="Spam listings"):
    return await client.post(
        f"/api/v1/moderation/accounts/{account}/{action}", json={"reason": reason}, headers=headers
    )


async def sign_in(client: AsyncClient, email=EMAIL):
    return await client.post("/api/v1/auth/sign-in", json={"email": email, "password": "secret123"})


def register(email: str, phone: str) -> dict:
    return {
        "display_name": "Second try",
        "email": email,
        "phone": phone,
        "role": "provider",
        "password": "secret123",
    }


async def test_a_warning_is_visible_on_the_account(client: AsyncClient, provider, moderator):
    target = await account_id(client, provider)

    response = await act(client, moderator, target, "warn", "Misleading listing photos")
    warnings = (await client.get("/api/v1/accounts/me/warnings", headers=provider)).json()

    assert response.status_code == 200
    assert response.json()["status"] == "active"
    [step] = response.json()["history"]
    assert step["kind"] == "warning"
    assert step["created_by"] == "Staff moderator"
    assert [w["reason"] for w in warnings] == ["Misleading listing photos"]
    assert "created_by" not in warnings[0]
    assert (await sign_in(client)).status_code == 200


async def test_a_suspension_blocks_sign_in_until_its_time_is_up(
    client: AsyncClient, sessionmaker, provider, moderator, monkeypatch
):
    target = await account_id(client, provider)
    start = datetime.now(UTC)

    response = await act(client, moderator, target, "suspend")
    refused = await sign_in(client)
    current = await client.get("/api/v1/accounts/me", headers=provider)

    assert response.status_code == 200
    assert response.json()["status"] == "suspended"
    until = datetime.fromisoformat(response.json()["suspended_until"])
    assert timedelta(days=7) - timedelta(minutes=1) < until - start <= timedelta(days=7, minutes=1)
    assert refused.status_code == 403
    assert refused.json()["detail"][0]["type"] == "account_suspended"
    assert "suspended until" in refused.json()["detail"][0]["msg"]
    assert current.status_code == 403
    async with sessionmaker() as session:
        tokens = (await session.scalars(select(RefreshToken))).all()
        mine = [t for t in tokens if str(t.account_id) == target]
        assert mine and all(t.revoked_at is not None for t in mine)

    monkeypatch.setattr(auth, "now", lambda: start + timedelta(days=7, minutes=1))
    restored = await sign_in(client)
    listed = await client.get(f"/api/v1/moderation/accounts/{target}", headers=moderator)

    assert restored.status_code == 200
    assert restored.json()["account"]["status"] == "active"
    assert listed.json()["status"] == "active"
    assert listed.json()["suspended_until"] is None


async def test_the_suspension_length_is_the_platform_setting(
    client: AsyncClient, provider, moderator, admin
):
    target = await account_id(client, provider)
    changed = await client.patch(
        "/api/v1/admin/settings", json={"suspension_days": "3"}, headers=admin
    )
    assert changed.is_success, changed.text

    response = await act(client, moderator, target, "suspend")

    until = datetime.fromisoformat(response.json()["suspended_until"])
    assert timedelta(days=2, hours=23) < until - datetime.now(UTC) <= timedelta(days=3)


async def test_a_ban_rejects_the_same_email_and_phone(client: AsyncClient, provider, moderator):
    target = await account_id(client, provider)

    response = await act(client, moderator, target, "ban", "Fraudulent payments")
    refused = await sign_in(client)
    same_email = await client.post("/api/v1/accounts", json=register(EMAIL, "+380673333333"))
    same_phone = await client.post("/api/v1/accounts", json=register("new@example.com", PHONE))

    assert response.json()["status"] == "banned"
    assert refused.status_code == 403
    assert error_type(refused) == "account_banned"
    assert "support@adify.local" in refused.json()["detail"][0]["msg"]
    assert same_email.status_code == 403
    assert error_type(same_email) == "email_banned"
    assert same_phone.status_code == 403
    assert error_type(same_phone) == "phone_banned"


async def test_another_moderator_reviews_the_appeal(
    client: AsyncClient, provider, moderator, other_moderator
):
    target = await account_id(client, provider)
    await act(client, moderator, target, "ban")

    own = await act(client, moderator, target, "reinstate", "Appeal upheld")
    other = await act(client, other_moderator, target, "reinstate", "Appeal upheld")
    registration = await client.post("/api/v1/accounts", json=register("new@example.com", PHONE))

    assert own.status_code == 403
    assert error_type(own) == "different_moderator_required"
    assert other.status_code == 200
    assert other.json()["status"] == "active"
    assert [s["kind"] for s in other.json()["history"]] == ["reinstatement", "ban"]
    assert (await sign_in(client)).status_code == 200
    # The ban's contacts are released; the phone is still taken by the reinstated account.
    assert error_type(registration) == "phone_taken"


async def test_an_administrator_may_reinstate_their_own_suspension(
    client: AsyncClient, provider, admin
):
    target = await account_id(client, provider)
    await act(client, admin, target, "suspend")

    response = await act(client, admin, target, "reinstate", "Suspended by mistake")

    assert response.status_code == 200
    assert response.json()["status"] == "active"


async def test_steps_that_do_not_fit_the_state_are_refused(
    client: AsyncClient, provider, moderator
):
    target = await account_id(client, provider)

    not_sanctioned = await act(client, moderator, target, "reinstate")
    await act(client, moderator, target, "suspend")
    twice = await act(client, moderator, target, "suspend")
    ban_while_suspended = await act(client, moderator, target, "ban")
    banned_again = await act(client, moderator, target, "ban")
    warn_banned = await act(client, moderator, target, "warn")

    assert error_type(not_sanctioned) == "account_active"
    assert error_type(twice) == "account_suspended"
    assert ban_while_suspended.status_code == 200
    assert error_type(banned_again) == "account_banned"
    assert error_type(warn_banned) == "account_banned"


async def test_staff_accounts_are_not_moderated_here(client: AsyncClient, moderator, admin):
    found = (await client.get("/api/v1/moderation/accounts", headers=moderator)).json()
    admin_id = await account_id(client, admin)

    response = await act(client, moderator, admin_id, "ban")

    assert found == []
    assert response.status_code == 409
    assert error_type(response) == "staff_account"


async def test_only_moderators_and_administrators_moderate(
    client: AsyncClient, sessionmaker, provider
):
    customer = await sign_up(
        client, sessionmaker, "customer", "customer@example.com", "+380671111111"
    )
    target = await account_id(client, provider)

    for headers in (customer, provider):
        response = await act(client, headers, target, "warn")
        assert response.status_code == 403
        assert error_type(response) == "moderation_required"
        listed = await client.get("/api/v1/moderation/accounts", headers=headers)
        assert listed.status_code == 403


async def test_moderators_find_accounts_and_see_their_history(
    client: AsyncClient, sessionmaker, provider, moderator
):
    await sign_up(client, sessionmaker, "customer", "olena@example.com", "+380671111111")
    target = await account_id(client, provider)
    await act(client, moderator, target, "warn", "First")
    await act(client, moderator, target, "suspend", "Second")

    by_email = await client.get("/api/v1/moderation/accounts?q=PROVIDER@", headers=moderator)
    by_phone = await client.get("/api/v1/moderation/accounts?q=111111", headers=moderator)
    everyone = await client.get("/api/v1/moderation/accounts", headers=moderator)
    detail = await client.get(f"/api/v1/moderation/accounts/{target}", headers=moderator)

    assert [a["email"] for a in by_email.json()] == [EMAIL]
    assert [a["email"] for a in by_phone.json()] == ["olena@example.com"]
    assert len(everyone.json()) == 2
    assert [(s["kind"], s["reason"]) for s in detail.json()["history"]] == [
        ("suspension", "Second"),
        ("warning", "First"),
    ]


async def test_each_step_is_audited(client: AsyncClient, sessionmaker, provider, moderator):
    from adify_api.audit.models import AuditEntry

    target = await account_id(client, provider)
    await act(client, moderator, target, "warn", "Rude messages")
    await act(client, moderator, target, "suspend", "Repeated")

    async with sessionmaker() as session:
        entries = (
            await session.scalars(
                select(AuditEntry)
                .where(AuditEntry.target_id == target)
                .order_by(AuditEntry.created_at)
            )
        ).all()
    assert [e.action for e in entries] == ["account.warned", "account.suspended"]
    assert entries[0].details["reason"] == "Rude messages"
    assert "ends_at" in entries[1].details


async def test_a_reason_is_required_and_unknown_accounts_are_not_found(
    client: AsyncClient, provider, moderator
):
    target = await account_id(client, provider)

    blank = await act(client, moderator, target, "warn", "   ")
    missing = await act(client, moderator, MISSING, "warn")
    missing_detail = await client.get(f"/api/v1/moderation/accounts/{MISSING}", headers=moderator)

    assert blank.status_code == 422
    assert missing.status_code == 404
    assert error_type(missing) == "account_not_found"
    assert missing_detail.status_code == 404
