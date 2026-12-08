"""ADY-053: administrators change platform settings without code changes (FR-113, FR-116)."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from conftest import save_setting
from httpx import AsyncClient
from sqlalchemy import select
from test_orders import sign_up
from test_payments import FakeMono
from test_start_work import create_order, get_order, pay, set_order

from adify_api.accounts.models import Account, AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.core.config import get_settings
from adify_api.core.security import hash_password
from adify_api.orders.models import Order, OrderStatus
from adify_api.orders.workflow import cancel_unstarted_orders
from adify_api.payments.mono import get_mono
from adify_api.platform_settings.schemas import SettingsUpdate
from adify_api.platform_settings.service import (
    DEFAULTS,
    SPECS,
    PlatformSettings,
    current_settings,
)

pytestmark = pytest.mark.anyio

SETTINGS = "/api/v1/admin/settings"
HISTORY = "/api/v1/admin/settings/history"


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


async def staff(client: AsyncClient, sessionmaker, role: AccountRole, email: str, phone: str):
    """Staff accounts cannot register (FR-109); ADY-052 will create them, so insert one."""
    async with sessionmaker() as session:
        session.add(
            Account(
                id=uuid.uuid4(),
                display_name=f"Staff {role.value}",
                email=email,
                phone=phone,
                password_hash=hash_password("secret123"),
                role=role,
                email_verified=True,
                phone_verified=True,
            )
        )
        await session.commit()
    tokens = await client.post(
        "/api/v1/auth/sign-in", json={"email": email, "password": "secret123"}
    )
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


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


def values(response) -> dict[str, str]:
    return {setting["key"]: setting["value"] for setting in response.json()["settings"]}


def errors(response) -> dict[str, tuple[str, str]]:
    return {e["loc"][-1]: (e["type"], e["msg"]) for e in response.json()["detail"]}


async def change(client: AsyncClient, headers, **body):
    return await client.patch(SETTINGS, json=body, headers=headers)


# The settings and their defaults


def test_every_setting_has_a_spec_a_field_and_a_usable_default():
    keys = [spec.key for spec in SPECS]

    assert keys == list(PlatformSettings.__dataclass_fields__)
    assert keys == list(SettingsUpdate.model_fields)
    for spec in SPECS:
        assert spec.check(spec.default) is None, spec.key


async def test_the_administrator_sees_every_setting_with_its_default(client: AsyncClient, admin):
    response = await client.get(SETTINGS, headers=admin)

    assert response.status_code == 200
    settings = {setting["key"]: setting for setting in response.json()["settings"]}
    assert list(settings) == [spec.key for spec in SPECS]
    commission = settings["commission_percent"]
    assert commission["value"] == "10.00"
    assert commission["default"] == "10.00"
    assert (commission["minimum"], commission["maximum"]) == ("0", "30")
    assert commission["unit"] == "%"
    assert commission["updated_at"] is None
    start = settings["paid_order_start_timeout_days"]
    assert (start["value"], start["maximum"]) == ("7", "8")
    assert start["limit_note"] == "Mono cancels an unfinalized hold after 9 days."
    assert values(response) == {
        "commission_percent": "10.00",
        "unpaid_order_timeout_days": "30",
        "paid_order_start_timeout_days": "7",
        "review_auto_complete_days": "14",
        "counter_evidence_business_days": "3",
        "suspension_days": "7",
        "max_listing_attachments": "5",
        "max_attachment_size_mb": "10",
    }


async def test_only_administrators_see_or_change_settings(
    client: AsyncClient, sessionmaker, customer
):
    moderator = await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )

    for path in (SETTINGS, HISTORY):
        assert (await client.get(path)).status_code == 401
        for headers in (customer, moderator):
            response = await client.get(path, headers=headers)
            assert response.status_code == 403
            assert response.json()["detail"][0]["type"] == "administrator_required"
    refused = await change(client, moderator, commission_percent=12)
    assert refused.status_code == 403
    async with sessionmaker() as session:
        assert (await current_settings(session)).commission_percent == DEFAULTS.commission_percent


# Changing settings


async def test_the_administrator_changes_the_commission_and_the_log_shows_it(
    client: AsyncClient, admin
):
    response = await change(client, admin, commission_percent=12)

    assert response.status_code == 200
    assert values(response)["commission_percent"] == "12.00"
    changed = next(s for s in response.json()["settings"] if s["key"] == "commission_percent")
    assert changed["updated_at"] is not None
    history = (await client.get(HISTORY, headers=admin)).json()
    assert len(history) == 1
    assert history[0]["key"] == "commission_percent"
    assert history[0]["label"] == "Platform commission"
    assert (history[0]["old_value"], history[0]["new_value"]) == ("10.00", "12.00")
    assert history[0]["changed_by"]["display_name"] == "Staff administrator"
    assert history[0]["changed_at"] is not None


async def test_each_change_is_audited_with_its_old_and_new_value(
    client: AsyncClient, admin, sessionmaker
):
    await change(client, admin, commission_percent="12.5", paid_order_start_timeout_days=5)
    await change(client, admin, paid_order_start_timeout_days=8, suspension_days=7)

    history = (await client.get(HISTORY, headers=admin)).json()

    # Newest first; keeping the suspension at its 7 days is not a change.
    assert [(h["key"], h["old_value"], h["new_value"]) for h in history] == [
        ("paid_order_start_timeout_days", "5", "8"),
        ("commission_percent", "10.00", "12.50"),
        ("paid_order_start_timeout_days", "7", "5"),
    ]
    async with sessionmaker() as session:
        entries = list(await session.scalars(select(AuditEntry)))
    assert {entry.action for entry in entries} == {"platform_setting.changed"}
    assert {entry.target_type for entry in entries} == {"platform_setting"}


async def test_a_commission_above_30_percent_is_rejected(client: AsyncClient, admin):
    response = await change(client, admin, commission_percent=35)

    assert response.status_code == 422
    assert errors(response) == {"commission_percent": ("setting_out_of_range", "Use 0 to 30%.")}
    after = await client.get(SETTINGS, headers=admin)
    assert values(after)["commission_percent"] == "10.00"


async def test_the_start_timeout_stays_within_the_mono_hold(client: AsyncClient, admin):
    response = await change(client, admin, paid_order_start_timeout_days=9)

    assert response.status_code == 422
    assert errors(response) == {
        "paid_order_start_timeout_days": (
            "setting_out_of_range",
            "Use 1 to 8 days. Mono cancels an unfinalized hold after 9 days.",
        )
    }


async def test_one_unusable_value_saves_nothing_and_every_error_is_reported(
    client: AsyncClient, admin
):
    response = await change(
        client,
        admin,
        commission_percent=12,
        paid_order_start_timeout_days=0,
        max_listing_attachments="2.5",
        suspension_days=400,
    )

    assert response.status_code == 422
    assert errors(response) == {
        "paid_order_start_timeout_days": (
            "setting_out_of_range",
            "Use 1 to 8 days. Mono cancels an unfinalized hold after 9 days.",
        ),
        "suspension_days": ("setting_out_of_range", "Use 1 to 365 days."),
        "max_listing_attachments": ("setting_not_whole", "Use a whole number."),
    }
    assert values(await client.get(SETTINGS, headers=admin))["commission_percent"] == "10.00"
    assert (await client.get(HISTORY, headers=admin)).json() == []


@pytest.mark.parametrize(
    ("body", "error_type"),
    [
        ({"commission_percent": "12.345"}, "setting_precision"),
        ({"commission_percent": None}, "null_not_allowed"),
        ({"commission_percent": "a lot"}, "decimal_parsing"),
        ({"platform_mood": 1}, "extra_forbidden"),
    ],
)
async def test_rejects_values_that_are_not_settings(client: AsyncClient, admin, body, error_type):
    response = await client.patch(SETTINGS, json=body, headers=admin)

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == error_type


async def test_saving_the_same_values_changes_nothing(client: AsyncClient, admin):
    response = await change(client, admin, commission_percent="10.00", suspension_days=7)

    assert response.status_code == 200
    assert (await client.get(HISTORY, headers=admin)).json() == []
    assert all(s["updated_at"] is None for s in response.json()["settings"])


async def test_a_saved_value_outside_a_narrowed_range_is_clamped(sessionmaker):
    await save_setting(sessionmaker, "paid_order_start_timeout_days", 12)

    async with sessionmaker() as session:
        settings = await current_settings(session)

    assert settings.paid_order_start_timeout_days == 8


# Where the settings take effect


async def test_orders_keep_the_commission_they_were_created_with(
    client: AsyncClient, mono, admin, customer, provider
):
    before = await create_order(client, customer, provider)
    assert (await change(client, admin, commission_percent=12)).is_success
    after = await create_order(client, customer, provider)

    for order in (before, after):
        await pay(client, mono, customer, order)
        assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
        assert (await client.post(f"/api/v1/orders/{order}/review", headers=provider)).is_success
        accepted = await client.post(f"/api/v1/orders/{order}/accept", headers=customer)
        assert accepted.json()["status"] == "done"

    old = await get_order(client, before, provider)
    new = await get_order(client, after, provider)
    assert (old["price_uah"], old["commission_percent"]) == ("3000.00", "10.00")
    assert (old["platform_fee_uah"], old["provider_payout_uah"]) == ("300.00", "2700.00")
    assert (new["commission_percent"], new["platform_fee_uah"]) == ("12.00", "360.00")
    assert new["provider_payout_uah"] == "2640.00"


async def test_the_fee_is_rounded_to_the_kopiyka(sessionmaker, client, customer, provider, admin):
    assert (await change(client, admin, commission_percent="12.35")).is_success
    order = await create_order(client, customer, provider)
    await set_order(sessionmaker, order, price=333)

    seen = await get_order(client, order, customer)

    # 333 × 12.35% = 41.1255 UAH
    assert (seen["platform_fee_uah"], seen["provider_payout_uah"]) == ("41.13", "291.87")


async def test_a_shorter_start_timeout_applies_to_paid_orders(
    client: AsyncClient, mono, sessionmaker, admin, customer, provider
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    paid_at = datetime(2026, 11, 1, 12, tzinfo=UTC)
    await set_order(sessionmaker, order, paid_at=paid_at)
    assert (await change(client, admin, paid_order_start_timeout_days=3)).is_success

    seen = await get_order(client, order, provider)
    deadline = datetime.fromisoformat(seen["start_deadline"]).replace(tzinfo=UTC)
    assert deadline == paid_at + timedelta(days=3)
    async with sessionmaker() as session:
        early = await cancel_unstarted_orders(session, mono, paid_at + timedelta(days=2))
        due = await cancel_unstarted_orders(session, mono, paid_at + timedelta(days=3))
        stored = await session.get(Order, uuid.UUID(order))

    assert early == []
    assert [o.id for o in due] == [uuid.UUID(order)]
    assert stored is not None and stored.status == OrderStatus.CANCELED


async def test_attachment_limits_follow_the_settings(client: AsyncClient, admin, provider):
    assert (
        await change(client, admin, max_listing_attachments=1, max_attachment_size_mb=2)
    ).is_success
    listing = await client.post(
        "/api/v1/listings/offers",
        json={
            "category": "website-banners",
            "title": "Your brand on a design journal",
            "description": "A display banner placement on an independent design journal.",
            "price_uah": "3500",
            "delivery_days": 5,
            "expiry_date": (datetime.now(UTC).date() + timedelta(days=30)).isoformat(),
        },
        headers=provider,
    )
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    path = f"/api/v1/listings/{listing.json()['id']}/attachments?filename=a.png"

    first = await client.post(path, content=png, headers=provider)
    second = await client.post(path, content=png, headers=provider)

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["detail"][0]["msg"] == "A listing can have at most 1 attachments."


async def test_anyone_reads_the_public_settings(client: AsyncClient, admin):
    assert (await client.get("/api/v1/settings/public")).json() == {
        "commission_percent": "10.00",
        "max_listing_attachments": 5,
        "max_attachment_size_mb": 10,
    }
    await change(client, admin, max_listing_attachments=8, commission_percent=12)

    public = (await client.get("/api/v1/settings/public")).json()

    assert public == {
        "commission_percent": "12.00",
        "max_listing_attachments": 8,
        "max_attachment_size_mb": 10,
    }
