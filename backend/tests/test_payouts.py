"""ADY-028: the provider's payout IBAN and the payout of a done order."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from test_orders import sign_up
from test_payments import FakeMono, error_type
from test_start_work import create_order, get_order, pay

from adify_api.core.config import get_settings
from adify_api.orders.models import Order
from adify_api.orders.workflow import complete_reviewed_orders
from adify_api.payments.mono import get_mono
from adify_api.payouts.iban import check_digits_valid
from adify_api.payouts.service import add_business_days, payout_date

pytestmark = pytest.mark.anyio

# Valid Ukrainian IBANs: UA, check digits, bank code, and account number.
IBAN = "UA573220010000026007233566001"
OTHER_IBAN = "UA223052990000026001234567890"
WRONG_CHECK_DIGIT = "UA583220010000026007233566001"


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


async def save_iban(client: AsyncClient, headers, iban: str):
    return await client.put("/api/v1/accounts/me/payout-iban", json={"iban": iban}, headers=headers)


async def complete(client: AsyncClient, mono: FakeMono, customer, provider) -> str:
    """A 3,000 UAH order taken through payment, work, and review to done."""
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    assert (await client.post(f"/api/v1/orders/{order}/review", headers=provider)).is_success
    accepted = await client.post(f"/api/v1/orders/{order}/accept", headers=customer)
    assert accepted.json()["status"] == "done"
    return order


@pytest.mark.parametrize(
    ("iban", "kind"),
    [
        ("UA12345", "iban_format"),
        ("PL61109010140000071219812874", "iban_format"),
        ("UA57322001000002600723356600", "iban_format"),
        (WRONG_CHECK_DIGIT, "iban_check_digits"),
    ],
)
async def test_an_unusable_iban_is_rejected(client: AsyncClient, provider, iban, kind):
    response = await save_iban(client, provider, iban)

    assert response.status_code == 422
    assert error_type(response) == kind
    me = await client.get("/api/v1/accounts/me", headers=provider)
    assert me.json()["payout_iban"] is None


async def test_a_valid_iban_is_saved_without_spaces(client: AsyncClient, provider):
    spaced = "ua57 3220 0100 0002 6007 2335 6600 1"

    response = await save_iban(client, provider, spaced)

    assert response.status_code == 200
    assert response.json()["payout_iban"] == IBAN
    me = await client.get("/api/v1/accounts/me", headers=provider)
    assert me.json()["payout_iban"] == IBAN


async def test_only_providers_save_a_payout_iban(client: AsyncClient, customer):
    response = await save_iban(client, customer, IBAN)

    assert response.status_code == 403
    assert error_type(response) == "not_provider"


async def test_a_done_order_schedules_the_payout_less_the_fee(
    client: AsyncClient, mono, customer, provider
):
    await save_iban(client, provider, IBAN)

    order = await complete(client, mono, customer, provider)
    payout = (await get_order(client, order, provider))["payout"]

    assert payout["status"] == "scheduled"
    assert Decimal(payout["amount_uah"]) == Decimal("2700")
    assert Decimal(payout["platform_fee_uah"]) == Decimal("300")
    assert Decimal(payout["commission_percent"]) == Decimal("10")
    assert payout["iban"] == "UA57 •••• 6001"
    assert payout["scheduled_for"] == payout_date(datetime.now(UTC)).isoformat()


async def test_the_customer_never_sees_the_payout(client: AsyncClient, mono, customer, provider):
    await save_iban(client, provider, IBAN)

    order = await complete(client, mono, customer, provider)

    assert (await get_order(client, order, customer))["payout"] is None


async def test_an_order_not_done_has_no_payout(client: AsyncClient, mono, customer, provider):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)

    assert (await get_order(client, order, provider))["payout"] is None


async def test_a_payout_waits_for_the_iban_and_is_scheduled_once_saved(
    client: AsyncClient, mono, customer, provider
):
    order = await complete(client, mono, customer, provider)
    waiting = (await get_order(client, order, provider))["payout"]

    await save_iban(client, provider, IBAN)
    scheduled = (await get_order(client, order, provider))["payout"]

    assert waiting["status"] == "awaiting_iban"
    assert waiting["iban"] is None
    assert waiting["scheduled_for"] is None
    assert Decimal(waiting["amount_uah"]) == Decimal("2700")
    assert scheduled["status"] == "scheduled"
    assert scheduled["iban"] == "UA57 •••• 6001"
    assert scheduled["scheduled_for"] == payout_date(datetime.now(UTC)).isoformat()


async def test_a_scheduled_payout_follows_a_changed_iban(
    client: AsyncClient, mono, customer, provider
):
    await save_iban(client, provider, IBAN)
    order = await complete(client, mono, customer, provider)
    before = (await get_order(client, order, provider))["payout"]

    await save_iban(client, provider, OTHER_IBAN)
    after = (await get_order(client, order, provider))["payout"]

    assert after["iban"] == "UA22 •••• 7890"
    assert after["scheduled_for"] == before["scheduled_for"]


async def test_automatic_completion_schedules_the_payout(
    client: AsyncClient, mono, customer, provider, sessionmaker
):
    """ADY-027: work accepted by the review window is paid out like accepted work."""
    now = datetime(2026, 12, 4, 12, tzinfo=UTC)  # a Friday
    await save_iban(client, provider, IBAN)
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    async with sessionmaker() as session:
        await session.execute(
            update(Order)
            .where(Order.id == uuid.UUID(order))
            .values(review_started_at=now - timedelta(days=14))
        )
        await session.commit()

    async with sessionmaker() as session:
        [completed] = await complete_reviewed_orders(session, now)
    payout = (await get_order(client, order, provider))["payout"]

    assert str(completed.id) == order
    assert payout["status"] == "scheduled"
    assert Decimal(payout["amount_uah"]) == Decimal("2700")
    assert Decimal(payout["platform_fee_uah"]) == Decimal("300")
    assert payout["scheduled_for"] == "2026-12-08"


def test_check_digits_follow_iso_13616():
    assert check_digits_valid(IBAN)
    assert check_digits_valid(OTHER_IBAN)
    assert not check_digits_valid(WRONG_CHECK_DIGIT)


@pytest.mark.parametrize(
    ("done", "due"),
    [
        # Monday → Wednesday.
        (datetime(2026, 12, 7, 10, tzinfo=UTC), date(2026, 12, 9)),
        # Thursday → Monday.
        (datetime(2026, 12, 10, 10, tzinfo=UTC), date(2026, 12, 14)),
        # Friday → Tuesday.
        (datetime(2026, 12, 11, 10, tzinfo=UTC), date(2026, 12, 15)),
        # Friday 23:30 UTC is already Saturday in Kyiv → Tuesday.
        (datetime(2026, 12, 11, 23, 30, tzinfo=UTC), date(2026, 12, 15)),
        # Sunday → Tuesday.
        (datetime(2026, 12, 13, 10, tzinfo=UTC), date(2026, 12, 15)),
    ],
)
def test_the_payout_is_due_two_business_days_after_done(done, due):
    assert payout_date(done) == due


def test_business_days_skip_weekends():
    assert add_business_days(date(2026, 12, 11), 1) == date(2026, 12, 14)
