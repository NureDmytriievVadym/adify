"""ADY-027: unpaid, review, and not-started order timeouts (FR-048–FR-050, FR-132)."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from conftest import save_setting
from test_orders import sign_up
from test_payments import FakeMono, invoice, send_webhook
from test_start_work import create_order, get_order, pay

from adify_api import jobs
from adify_api.core.config import get_settings
from adify_api.orders.models import Order, OrderStatus, PaymentContext
from adify_api.orders.workflow import (
    cancel_unpaid_orders,
    cancel_unstarted_orders,
    complete_reviewed_orders,
)
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 4, 12, tzinfo=UTC)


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


async def set_order(sessionmaker, order: str, **values) -> None:
    from sqlalchemy import update

    async with sessionmaker() as session:
        await session.execute(update(Order).where(Order.id == uuid.UUID(order)).values(**values))
        await session.commit()


async def get_order_status(client, order: str, headers) -> str:
    return (await get_order(client, order, headers))["status"]


async def test_an_unpaid_order_is_canceled_after_thirty_days(
    client, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await set_order(sessionmaker, order, created_at=NOW - timedelta(days=31))

    async with sessionmaker() as session:
        canceled = await cancel_unpaid_orders(session, None, NOW)

    assert [str(item.id) for item in canceled] == [order]
    seen = await get_order(client, order, customer)
    assert seen["status"] == "canceled"
    assert seen["cancel_reason"] == "unpaid_timeout"


async def test_unpaid_timeout_cancels_the_initial_payment_only(
    client, customer, provider, sessionmaker
):
    initial = await create_order(client, customer, provider)
    additional = await create_order(client, customer, provider)
    old = NOW - timedelta(days=31)
    await set_order(sessionmaker, initial, created_at=old)
    await set_order(
        sessionmaker,
        additional,
        created_at=old,
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.PAID,
        additional_amount_due=Decimal("500.00"),
    )

    async with sessionmaker() as session:
        canceled = await cancel_unpaid_orders(session, None, NOW)

    assert [str(order.id) for order in canceled] == [initial]
    seen = await get_order(client, initial, customer)
    assert seen["status"] == "canceled"
    assert seen["cancel_reason"] == "unpaid_timeout"
    assert seen["canceled_at"] is not None
    assert await get_order_status(client, additional, customer) == "awaiting_payment"


async def test_unpaid_timeout_invalidates_an_open_invoice(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await client.post(f"/api/v1/orders/{order}/payment", headers=customer)
    await set_order(sessionmaker, order, created_at=NOW - timedelta(days=31))

    async with sessionmaker() as session:
        canceled = await cancel_unpaid_orders(session, mono, NOW)

    assert [str(item.id) for item in canceled] == [order]
    assert mono.removed == ["inv1"]
    payment = (await client.get(f"/api/v1/orders/{order}/payment", headers=customer)).json()
    assert payment["status"] == "expired"


async def test_unpaid_timeout_follows_the_platform_setting(
    client, sessionmaker, customer, provider
):
    await save_setting(sessionmaker, "unpaid_order_timeout_days", 2)
    order = await create_order(client, customer, provider)
    await set_order(sessionmaker, order, created_at=NOW - timedelta(days=3))

    async with sessionmaker() as session:
        canceled = await cancel_unpaid_orders(session, None, NOW)

    assert [str(item.id) for item in canceled] == [order]


async def test_a_reviewed_order_completes_after_fourteen_days(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    await set_order(sessionmaker, order, review_started_at=NOW - timedelta(days=14))

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert [str(item.id) for item in completed] == [order]
    seen = await get_order(client, order, customer)
    assert seen["status"] == "done"
    assert seen["completed_at"] is not None


async def test_a_reviewed_order_does_not_complete_early(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    await set_order(sessionmaker, order, review_started_at=NOW - timedelta(days=13))

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert completed == []
    assert await get_order_status(client, order, customer) == "in_review"


async def test_auto_completion_withdraws_a_pending_change_request(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    requested = await client.post(
        f"/api/v1/orders/{order}/change-requests",
        json={"message": "Please adjust the banner."},
        headers=customer,
    )
    assert requested.status_code == 201
    await set_order(sessionmaker, order, review_started_at=NOW - timedelta(days=14))

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert [str(item.id) for item in completed] == [order]
    seen = await get_order(client, order, customer)
    assert seen["status"] == "done"
    assert seen["change_requests"][0]["status"] == "withdrawn"


async def test_a_disputed_order_is_skipped(client, sessionmaker, customer, provider):
    order = await create_order(client, customer, provider)
    await set_order(
        sessionmaker,
        order,
        status=OrderStatus.DISPUTED,
        review_started_at=NOW - timedelta(days=14),
    )

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert completed == []
    assert await get_order_status(client, order, customer) == "disputed"


async def test_an_unpaid_increase_blocks_automatic_completion(
    client, sessionmaker, customer, provider
):
    order = await create_order(client, customer, provider)
    await set_order(
        sessionmaker,
        order,
        status=OrderStatus.IN_REVIEW,
        review_started_at=NOW - timedelta(days=14),
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_REVIEW,
        additional_amount_due=Decimal("500.00"),
    )

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert completed == []
    assert await get_order_status(client, order, customer) == "in_review"


async def test_the_start_timeout_cancels_an_additional_payment_before_work(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await set_order(
        sessionmaker,
        order,
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.PAID,
        additional_amount_due=Decimal("500.00"),
        paid_at=NOW - timedelta(days=8),
    )

    async with sessionmaker() as session:
        canceled = await cancel_unstarted_orders(session, mono, NOW)

    assert [str(item.id) for item in canceled] == [order]
    assert mono.canceled == ["inv1"]
    seen = await get_order(client, order, customer)
    assert seen["status"] == "canceled"
    assert seen["cancel_reason"] == "start_timeout"


async def test_the_start_timeout_does_not_touch_work_after_it_started(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await set_order(
        sessionmaker,
        order,
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_PROGRESS,
        additional_amount_due=Decimal("500.00"),
        paid_at=NOW - timedelta(days=8),
    )

    async with sessionmaker() as session:
        canceled = await cancel_unstarted_orders(session, mono, NOW)

    assert canceled == []
    assert mono.canceled == []
    assert await get_order_status(client, order, customer) == "awaiting_payment"


async def test_an_additional_payment_returns_to_the_recorded_state(
    client, mono, customer, provider, sessionmaker
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await set_order(
        sessionmaker,
        order,
        status=OrderStatus.AWAITING_PAYMENT,
        payment_context=PaymentContext.ADDITIONAL,
        payment_return_status=OrderStatus.IN_PROGRESS,
        additional_amount_due=Decimal("500.00"),
        work_started_at=NOW - timedelta(days=1),
    )
    paid_at = (await get_order(client, order, customer))["paid_at"]

    started = await client.post(f"/api/v1/orders/{order}/payment", headers=customer)
    assert started.status_code == 201
    assert started.json()["amount_uah"] == "500.00"
    await send_webhook(client, mono, invoice("inv2", "hold"))

    seen = await get_order(client, order, customer)
    assert seen["status"] == "in_progress"
    assert seen["payment_context"] == "initial"
    assert seen["payment_return_status"] is None
    assert seen["additional_amount_due"] is None
    assert seen["paid_at"] == paid_at


async def test_review_auto_completion_follows_the_platform_setting(
    client, mono, customer, provider, sessionmaker
):
    await save_setting(sessionmaker, "review_auto_complete_days", 2)
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    await set_order(sessionmaker, order, review_started_at=NOW - timedelta(days=3))

    async with sessionmaker() as session:
        completed = await complete_reviewed_orders(session, NOW)

    assert [str(item.id) for item in completed] == [order]


async def test_the_review_job_reports_completed_orders(
    client, mono, customer, provider, sessionmaker, monkeypatch
):
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    await client.post(f"/api/v1/orders/{order}/start", headers=provider)
    await client.post(f"/api/v1/orders/{order}/review", headers=provider)
    await set_order(sessionmaker, order, review_started_at=NOW - timedelta(days=14))
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: sessionmaker)

    result = await jobs.run(NOW, job="review")

    assert result.orders_completed == 1
    assert result.orders_canceled == 0
    assert await get_order_status(client, order, customer) == "done"


async def test_a_job_run_reports_the_timeout_counts(
    client, sessionmaker, customer, provider, monkeypatch
):
    order = await create_order(client, customer, provider)
    await set_order(sessionmaker, order, created_at=NOW - timedelta(days=31))
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: sessionmaker)
    monkeypatch.setattr(jobs, "get_mono", lambda: None)

    result = await jobs.run(NOW, job="unpaid")

    assert result.orders_unpaid_canceled == 1
    assert result.orders_canceled == 1
    assert result.orders_completed == 0
    assert await get_order_status(client, order, customer) == "canceled"
