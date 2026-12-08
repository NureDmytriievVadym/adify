"""ADY-064: after work starts, a creative is replaced only with the provider's agreement
(FR-044, FR-120, FR-121)."""

import io
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import text
from test_orders import sign_up
from test_payments import FakeMono, error_type
from test_start_work import create_order, get_order, pay, set_order

from adify_api.core.config import get_settings
from adify_api.orders.models import OrderStatus
from adify_api.orders.workflow import complete_reviewed_orders
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture(autouse=True)
async def foreign_keys(sessionmaker):
    """PostgreSQL enforces foreign keys and the test SQLite does not by default: enforce them
    here so an insert ordered after the row that points at it fails as it would in production."""
    async with sessionmaker() as session:
        await session.execute(text("PRAGMA foreign_keys=ON"))
        await session.commit()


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
async def order(client, mono, customer, provider) -> str:
    """A website-banner order in progress with one validated 728×90 creative (version 1)."""
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    started = await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    assert started.json()["status"] == "in_progress", started.text
    return order


def png(width: int, height: int, colour: str = "white") -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (width, height), colour).save(image, "PNG")
    return image.getvalue()


async def first_creative(client: AsyncClient, order: str, headers) -> str:
    return (await get_order(client, order, headers))["creatives"][0]["id"]


async def request(
    client: AsyncClient,
    order: str,
    customer,
    creative: str,
    data: bytes | None = None,
    reason: str | None = "The sale moved to next week.",
):
    form = {"creative_id": creative}
    if reason is not None:
        form["reason"] = reason
    return await client.post(
        f"/api/v1/orders/{order}/creative-replacements",
        data=form,
        files={"file": ("new-banner.png", data if data is not None else png(300, 250, "red"))},
        headers=customer,
    )


async def answer(client: AsyncClient, order: str, provider, replacement: str, verb: str):
    return await client.post(
        f"/api/v1/orders/{order}/creative-replacements/{replacement}/{verb}", headers=provider
    )


async def test_a_request_replaces_nothing_yet(client: AsyncClient, customer, provider, order):
    creative = await first_creative(client, order, customer)
    proposal = png(300, 250, "red")

    response = await request(client, order, customer, creative, proposal)

    assert response.status_code == 200, response.text
    assert response.json()["accepted"] is True
    seen = await get_order(client, order, provider)
    assert seen["status"] == "in_progress"
    assert [c["version"] for c in seen["creatives"]] == [1]
    assert seen["creatives"][0]["replaced_at"] is None
    [pending] = seen["creative_replacements"]
    assert pending["status"] == "pending"
    assert pending["creative_id"] == creative
    assert pending["creative_version"] == 1
    assert pending["reason"] == "The sale moved to next week."
    assert pending["requested_by"]["role"] == "customer"
    assert pending["requested_at"] is not None
    assert pending["agreed_at"] is None
    assert pending["new_version"] is None
    assert (pending["width"], pending["height"]) == (300, 250)
    assert all(check["passed"] for check in pending["report"])
    downloaded = await client.get(pending["url"], headers=provider)
    assert downloaded.status_code == 200
    assert downloaded.content == proposal
    assert (await get_order(client, order, customer))["creative_replacement_allowed"] is False


@pytest.mark.parametrize("state", [OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW])
async def test_a_declined_replacement_leaves_the_creative_and_the_order(
    client: AsyncClient, sessionmaker, customer, provider, order, state
):
    await set_order(sessionmaker, order, status=state)
    creative = await first_creative(client, order, customer)
    requested = await request(client, order, customer, creative)
    replacement = requested.json()["order"]["creative_replacements"][0]["id"]

    response = await answer(client, order, provider, replacement, "decline")

    assert response.status_code == 200, response.text
    seen = response.json()
    assert seen["status"] == state.value
    [declined] = seen["creative_replacements"]
    assert declined["status"] == "declined"
    assert declined["answered_by"]["role"] == "provider"
    assert declined["answered_at"] is not None
    assert declined["agreed_at"] is None
    assert [(c["version"], c["replaced_at"]) for c in seen["creatives"]] == [(1, None)]
    assert (await get_order(client, order, customer))["creative_replacement_allowed"] is True


async def test_an_agreed_replacement_records_both_parties_and_takes_effect(
    client: AsyncClient, customer, provider, order
):
    creative = await first_creative(client, order, customer)
    first = await request(client, order, customer, creative)
    await answer(
        client, order, provider, first.json()["order"]["creative_replacements"][0]["id"], "decline"
    )
    proposal = png(728, 90, "blue")
    second = await request(client, order, customer, creative, proposal, reason=None)
    replacement = second.json()["order"]["creative_replacements"][1]["id"]

    response = await answer(client, order, provider, replacement, "agree")

    assert response.status_code == 200, response.text
    seen = response.json()
    assert seen["status"] == "in_progress"
    declined, agreed = seen["creative_replacements"]
    assert declined["status"] == "declined"
    assert agreed["status"] == "agreed"
    assert agreed["creative_id"] == creative
    assert agreed["reason"] is None
    assert agreed["requested_by"]["role"] == "customer"
    assert agreed["answered_by"]["role"] == "provider"
    assert agreed["agreed_at"] is not None
    assert agreed["agreed_at"] == agreed["answered_at"]
    assert agreed["new_version"] == 2
    old, new = seen["creatives"]
    assert old["replaced_at"] == agreed["agreed_at"]
    assert old["replaced_by_version"] == 2
    assert new["version"] == 2
    assert new["replaced_at"] is None
    assert (new["width"], new["height"]) == (728, 90)
    assert (await client.get(new["url"], headers=customer)).content == proposal
    assert (await client.get(agreed["url"], headers=customer)).content == proposal
    assert (await client.get(old["url"], headers=customer)).status_code == 200


async def test_a_failing_replacement_changes_nothing(
    client: AsyncClient, customer, provider, order
):
    creative = await first_creative(client, order, customer)

    response = await request(client, order, customer, creative, png(100, 100))

    assert response.status_code == 200, response.text
    assert response.json()["accepted"] is False
    failed = [c["name"] for c in response.json()["report"] if not c["passed"]]
    assert failed == ["dimensions"]
    seen = await get_order(client, order, provider)
    assert seen["status"] == "in_progress"
    assert seen["creative_replacements"] == []
    assert [(c["version"], c["replaced_at"]) for c in seen["creatives"]] == [(1, None)]
    assert (await get_order(client, order, customer))["creative_replacement_allowed"] is True


async def test_a_dispute_blocks_replacements_for_both(
    client: AsyncClient, sessionmaker, customer, provider, order
):
    creative = await first_creative(client, order, customer)
    requested = await request(client, order, customer, creative)
    replacement = requested.json()["order"]["creative_replacements"][0]["id"]
    await set_order(sessionmaker, order, status=OrderStatus.DISPUTED)

    again = await request(client, order, customer, creative)
    agreed = await answer(client, order, provider, replacement, "agree")
    declined = await answer(client, order, provider, replacement, "decline")

    for response in (again, agreed, declined):
        assert response.status_code == 409, response.text
        assert error_type(response) == "order_disputed"
    for headers in (customer, provider):
        seen = await get_order(client, order, headers)
        assert seen["creative_replacement_blocker"] == (
            "Creatives cannot be replaced while the order is disputed."
        )
        assert seen["creative_replacement_allowed"] is False
        assert seen["creative_replacements"][0]["status"] == "pending"
        assert [c["version"] for c in seen["creatives"]] == [1]


@pytest.mark.parametrize("state", [OrderStatus.PAID, OrderStatus.DONE, OrderStatus.CANCELED])
async def test_replacements_need_work_in_progress_or_review(
    client: AsyncClient, sessionmaker, customer, order, state
):
    await set_order(sessionmaker, order, status=state)
    creative = await first_creative(client, order, customer)

    response = await request(client, order, customer, creative)

    assert response.status_code == 409
    assert error_type(response) == "creative_replacement_closed"
    seen = await get_order(client, order, customer)
    assert seen["creative_replacement_allowed"] is False
    assert seen["creative_replacement_blocker"] is None


async def test_only_the_customer_requests_and_only_the_provider_answers(
    client: AsyncClient, sessionmaker, customer, provider, order
):
    creative = await first_creative(client, order, customer)
    as_provider = await request(client, order, provider, creative)
    requested = await request(client, order, customer, creative)
    replacement = requested.json()["order"]["creative_replacements"][0]["id"]
    as_customer = await answer(client, order, customer, replacement, "agree")
    outsider = await sign_up(client, sessionmaker, "provider", "other@example.com", "+380673333333")
    as_outsider = await answer(client, order, outsider, replacement, "agree")
    outsider_file = await client.get(
        requested.json()["order"]["creative_replacements"][0]["url"], headers=outsider
    )

    assert as_provider.status_code == 403
    assert error_type(as_provider) == "not_order_customer"
    assert as_customer.status_code == 403
    assert error_type(as_customer) == "not_order_provider"
    assert as_outsider.status_code == 403
    assert error_type(as_outsider) == "not_order_participant"
    assert outsider_file.status_code == 403
    seen = await get_order(client, order, customer)
    assert seen["creative_replacements"][0]["status"] == "pending"


async def test_one_request_waits_for_an_answer_at_a_time(
    client: AsyncClient, customer, provider, order
):
    creative = await first_creative(client, order, customer)
    requested = await request(client, order, customer, creative)
    replacement = requested.json()["order"]["creative_replacements"][0]["id"]

    again = await request(client, order, customer, creative)
    await answer(client, order, provider, replacement, "decline")
    twice = await answer(client, order, provider, replacement, "agree")

    assert again.status_code == 409
    assert error_type(again) == "creative_replacement_pending"
    assert twice.status_code == 409
    assert error_type(twice) == "creative_replacement_answered"


async def test_a_replaced_creative_cannot_be_replaced_again(
    client: AsyncClient, customer, provider, order
):
    creative = await first_creative(client, order, customer)
    requested = await request(client, order, customer, creative)
    replacement = requested.json()["order"]["creative_replacements"][0]["id"]
    agreed = await answer(client, order, provider, replacement, "agree")
    current = agreed.json()["creatives"][1]["id"]

    old = await request(client, order, customer, creative)
    new = await request(client, order, customer, current)

    assert old.status_code == 409
    assert error_type(old) == "creative_already_replaced"
    assert new.json()["accepted"] is True
    assert new.json()["order"]["creative_replacements"][1]["creative_version"] == 2


async def test_accepting_the_work_closes_an_unanswered_request(
    client: AsyncClient, sessionmaker, customer, provider, order
):
    await set_order(sessionmaker, order, status=OrderStatus.IN_REVIEW)
    creative = await first_creative(client, order, customer)
    await request(client, order, customer, creative)

    accepted = await client.post(f"/api/v1/orders/{order}/accept", headers=customer)

    assert accepted.json()["status"] == "done"
    [closed] = accepted.json()["creative_replacements"]
    assert closed["status"] == "withdrawn"
    assert [(c["version"], c["replaced_at"]) for c in accepted.json()["creatives"]] == [(1, None)]


async def test_review_timeout_closes_an_unanswered_request(
    client: AsyncClient, sessionmaker, customer, provider, order
):
    submitted = await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    assert submitted.status_code == 200, submitted.text
    creative = await first_creative(client, order, customer)
    requested = await request(client, order, customer, creative)
    assert requested.status_code == 200, requested.text

    now = datetime.now(UTC) + timedelta(days=30)
    async with sessionmaker() as session:
        await complete_reviewed_orders(session, now)

    completed = await get_order(client, order, customer)
    assert completed["status"] == "done"
    [closed] = completed["creative_replacements"]
    assert closed["status"] == "withdrawn"
    assert closed["answered_at"] == completed["completed_at"]


async def test_unknown_creatives_and_requests(client: AsyncClient, customer, provider, order):
    unknown = "00000000-0000-4000-8000-000000000000"

    no_creative = await request(client, order, customer, unknown)
    no_request = await answer(client, order, provider, unknown, "agree")
    no_file = await client.get(
        f"/api/v1/orders/{order}/creative-replacements/{unknown}/file", headers=customer
    )

    assert no_creative.status_code == 404
    assert error_type(no_creative) == "creative_not_found"
    assert no_request.status_code == 404
    assert error_type(no_request) == "creative_replacement_not_found"
    assert no_file.status_code == 404


async def test_a_reason_has_a_limit(client: AsyncClient, customer, order):
    creative = await first_creative(client, order, customer)

    response = await request(client, order, customer, creative, reason="x" * 2001)

    assert response.status_code == 422
    assert error_type(response) == "replacement_reason_too_long"
