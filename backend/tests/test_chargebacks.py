"""ADY-033: chargebacks through monobank freeze an order's funds and block its payout."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from httpx import AsyncClient
from test_orders import sign_up
from test_payments import FakeMono, error_type
from test_payouts import IBAN, OTHER_IBAN, complete, save_iban
from test_platform_settings import staff
from test_start_work import create_order, get_order, pay

from adify_api.accounts.models import AccountRole
from adify_api.core.config import get_settings
from adify_api.payments.mono import get_mono
from adify_api.payouts.service import payout_date

pytestmark = pytest.mark.anyio

MISSING = "00000000-0000-4000-8000-000000000000"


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
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


async def started(client: AsyncClient, mono: FakeMono, customer, provider) -> str:
    """An order in progress: Mono charged the held funds when work started."""
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    return order


async def open_chargeback(client: AsyncClient, admin, order: str, reason="Card not recognised"):
    return await client.post(
        f"/api/v1/admin/orders/{order}/chargebacks", json={"reason": reason}, headers=admin
    )


async def resolve(client: AsyncClient, admin, chargeback: str, note="Merchant won the case"):
    return await client.post(
        f"/api/v1/admin/chargebacks/{chargeback}/resolve", json={"note": note}, headers=admin
    )


async def test_a_chargeback_freezes_the_funds_and_blocks_the_payout(
    client: AsyncClient, mono, customer, provider, admin
):
    await save_iban(client, provider, IBAN)
    order = await complete(client, mono, customer, provider)

    response = await open_chargeback(client, admin, order)
    chargeback = response.json()
    seen_by_provider = await get_order(client, order, provider)

    assert response.status_code == 201
    assert chargeback["status"] == "open"
    assert Decimal(chargeback["amount_uah"]) == Decimal("3000")
    assert chargeback["reason"] == "Card not recognised"
    assert chargeback["opened_by"] == "Staff administrator"
    assert chargeback["order"]["payout_status"] == "frozen"
    assert seen_by_provider["funds_frozen"] is True
    assert seen_by_provider["status"] == "done"
    assert seen_by_provider["payout"]["status"] == "frozen"
    assert seen_by_provider["payout"]["scheduled_for"] is None
    assert (await get_order(client, order, customer))["funds_frozen"] is True
    [entry] = chargeback["audit"]
    assert entry["action"] == "chargeback.opened"
    assert entry["actor"] == "Staff administrator"
    assert entry["details"] == {
        "order_id": order,
        "amount": "3000.00",
        "reason": "Card not recognised",
    }


async def test_resolving_unfreezes_the_funds_and_reschedules_the_payout(
    client: AsyncClient, mono, customer, provider, admin
):
    await save_iban(client, provider, IBAN)
    order = await complete(client, mono, customer, provider)
    chargeback = (await open_chargeback(client, admin, order)).json()

    response = await resolve(client, admin, chargeback["id"])
    resolved = response.json()
    seen = await get_order(client, order, provider)

    assert response.status_code == 200
    assert resolved["status"] == "resolved"
    assert resolved["resolved_by"] == "Staff administrator"
    assert resolved["resolution_note"] == "Merchant won the case"
    assert resolved["order"]["payout_status"] == "scheduled"
    assert seen["funds_frozen"] is False
    assert seen["payout"]["status"] == "scheduled"
    assert seen["payout"]["scheduled_for"] == payout_date(datetime.now(UTC)).isoformat()
    assert [e["action"] for e in resolved["audit"]] == ["chargeback.opened", "chargeback.resolved"]
    assert resolved["audit"][1]["details"] == {"order_id": order, "note": "Merchant won the case"}


async def test_the_administrator_lists_chargebacks_open_first(
    client: AsyncClient, mono, customer, provider, admin
):
    first = await started(client, mono, customer, provider)
    second = await started(client, mono, customer, provider)
    resolved = (await open_chargeback(client, admin, first)).json()
    await resolve(client, admin, resolved["id"])
    await open_chargeback(client, admin, second)

    listed = (await client.get("/api/v1/admin/chargebacks", headers=admin)).json()

    assert [(c["order"]["id"], c["status"]) for c in listed] == [
        (second, "open"),
        (first, "resolved"),
    ]
    assert len(listed[1]["audit"]) == 2


async def test_a_chargeback_before_done_freezes_the_payout_created_later(
    client: AsyncClient, mono, customer, provider, admin
):
    await save_iban(client, provider, IBAN)
    order = await started(client, mono, customer, provider)
    chargeback = (await open_chargeback(client, admin, order)).json()

    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    await client.post(f"/api/v1/orders/{order}/accept", headers=customer)
    frozen = (await get_order(client, order, provider))["payout"]
    await resolve(client, admin, chargeback["id"])
    released = (await get_order(client, order, provider))["payout"]

    assert frozen["status"] == "frozen"
    assert Decimal(frozen["amount_uah"]) == Decimal("2700")
    assert released["status"] == "scheduled"


async def test_a_payout_without_an_iban_waits_for_it_after_the_chargeback(
    client: AsyncClient, mono, customer, provider, admin
):
    order = await complete(client, mono, customer, provider)
    chargeback = (await open_chargeback(client, admin, order)).json()

    await resolve(client, admin, chargeback["id"])

    payout = (await get_order(client, order, provider))["payout"]
    assert payout["status"] == "awaiting_iban"
    assert payout["scheduled_for"] is None


async def test_a_frozen_payout_follows_a_changed_iban_but_stays_frozen(
    client: AsyncClient, mono, customer, provider, admin
):
    await save_iban(client, provider, IBAN)
    order = await complete(client, mono, customer, provider)
    await open_chargeback(client, admin, order)

    await save_iban(client, provider, OTHER_IBAN)

    payout = (await get_order(client, order, provider))["payout"]
    assert payout["status"] == "frozen"
    assert payout["iban"] == "UA22 •••• 7890"


async def test_only_a_charged_order_can_have_a_chargeback(
    client: AsyncClient, mono, customer, provider, admin
):
    awaiting = await create_order(client, customer, provider)
    held = await create_order(client, customer, provider)
    await pay(client, mono, customer, held)

    for order in (awaiting, held):
        response = await open_chargeback(client, admin, order)
        assert response.status_code == 409
        assert error_type(response) == "order_not_charged"


async def test_one_open_chargeback_per_order(client: AsyncClient, mono, customer, provider, admin):
    order = await started(client, mono, customer, provider)
    chargeback = (await open_chargeback(client, admin, order)).json()

    again = await open_chargeback(client, admin, order)
    await resolve(client, admin, chargeback["id"])
    twice = await resolve(client, admin, chargeback["id"])
    after_resolution = await open_chargeback(client, admin, order)

    assert again.status_code == 409
    assert error_type(again) == "chargeback_open"
    assert twice.status_code == 409
    assert error_type(twice) == "chargeback_resolved"
    assert after_resolution.status_code == 201


async def test_only_administrators_handle_chargebacks(
    client: AsyncClient, sessionmaker, mono, customer, provider
):
    order = await started(client, mono, customer, provider)
    moderator = await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )

    for headers in (customer, provider, moderator):
        response = await open_chargeback(client, headers, order)
        assert response.status_code == 403
        assert error_type(response) == "administrator_required"
        listed = await client.get("/api/v1/admin/chargebacks", headers=headers)
        assert listed.status_code == 403


async def test_unknown_orders_and_chargebacks_are_not_found(client: AsyncClient, admin):
    order = await open_chargeback(client, admin, MISSING)
    chargeback = await resolve(client, admin, MISSING)

    assert order.status_code == 404
    assert error_type(order) == "order_not_found"
    assert chargeback.status_code == 404
    assert error_type(chargeback) == "chargeback_not_found"


async def test_a_reason_and_a_note_are_required(
    client: AsyncClient, mono, customer, provider, admin
):
    order = await started(client, mono, customer, provider)

    no_reason = await open_chargeback(client, admin, order, reason="   ")
    chargeback = (await open_chargeback(client, admin, order)).json()
    no_note = await resolve(client, admin, chargeback["id"], note="")

    assert no_reason.status_code == 422
    assert no_note.status_code == 422


async def test_chargeable_orders_are_charged_and_have_no_open_chargeback(
    client: AsyncClient, mono, customer, provider, admin
):
    charged = await started(client, mono, customer, provider)
    held = await create_order(client, customer, provider)
    await pay(client, mono, customer, held)

    def ids(response) -> list[str]:
        return [o["id"] for o in response.json()]

    before = await client.get("/api/v1/admin/chargebacks/orders", headers=admin)
    chargeback = (await open_chargeback(client, admin, charged)).json()
    during = await client.get("/api/v1/admin/chargebacks/orders", headers=admin)
    await resolve(client, admin, chargeback["id"])
    after = await client.get("/api/v1/admin/chargebacks/orders", headers=admin)

    assert ids(before) == [charged]
    assert Decimal(before.json()[0]["charged_uah"]) == Decimal("3000")
    assert ids(during) == []
    assert ids(after) == [charged]
