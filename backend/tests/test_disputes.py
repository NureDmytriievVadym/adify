"""ADY-030: either participant disputes an order with an explanation and evidence (FR-052)."""

import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from test_orders import sign_up
from test_payments import FakeMono, error_type
from test_start_work import create_order, get_order, pay, set_order

from adify_api.core.config import get_settings
from adify_api.core.malware import EICAR
from adify_api.orders.dispute_models import OrderDispute
from adify_api.orders.models import OrderStatus
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64
WHY = "The banner was published on the wrong page."


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path / "files"))
    return tmp_path / "files"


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
async def started(client, mono, storage, customer, provider) -> str:
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    return order


def url(order: str) -> str:
    return f"/api/v1/orders/{order}/dispute"


async def end_evidence_period(sessionmaker, order: str) -> None:
    """ADY-031: moves the counter-evidence deadline into the past, as if the business days
    went by, so a moderator can decide."""
    async with sessionmaker() as session:
        await session.execute(
            update(OrderDispute)
            .where(OrderDispute.order_id == uuid.UUID(order))
            .values(evidence_due_at=datetime.now(UTC) - timedelta(minutes=1))
        )
        await session.commit()


async def dispute(client: AsyncClient, order: str, headers, explanation=WHY, files=()):
    return await client.post(
        url(order),
        data={"explanation": explanation},
        files=[("files", item) for item in files] or None,
        headers=headers,
    )


@pytest.mark.parametrize("side", ["customer", "provider"])
async def test_either_participant_disputes_an_order_in_progress(
    client: AsyncClient, request, customer, provider, started, side
):
    response = await dispute(client, started, request.getfixturevalue(side))

    assert response.status_code == 201
    body = response.json()
    assert body["explanation"] == WHY
    assert body["opened_by"]["role"] == side
    assert body["files"] == []
    for headers in (customer, provider):
        assert (await get_order(client, started, headers))["status"] == "disputed"
        seen = await client.get(url(started), headers=headers)
        assert seen.json() == body


async def test_files_become_evidence_both_can_download(
    client: AsyncClient, customer, provider, started
):
    response = await dispute(client, started, customer, files=[("shot.png", PNG, "image/png")])

    [file] = response.json()["files"]
    assert (file["filename"], file["content_type"], file["size"]) == (
        "shot.png",
        "image/png",
        len(PNG),
    )
    download = await client.get(file["url"], headers=provider)
    assert download.content == PNG
    [entry] = (await get_order(client, started, provider))["evidence"]
    assert entry["files"][0]["id"] == file["id"]


async def test_an_order_in_review_can_be_disputed_before_the_deadline(
    client: AsyncClient, customer, provider, started
):
    await client.post(f"/api/v1/orders/{started}/review", headers=provider)

    response = await dispute(client, started, customer)

    assert response.status_code == 201


async def test_the_review_window_closes_the_right_to_dispute(
    client: AsyncClient, sessionmaker, customer, provider, started
):
    await client.post(f"/api/v1/orders/{started}/review", headers=provider)
    long_ago = datetime.now(UTC) - timedelta(days=15)
    await set_order(sessionmaker, started, review_started_at=long_ago)

    response = await dispute(client, started, customer)

    assert response.status_code == 409
    assert error_type(response) == "review_window_closed"
    assert (await get_order(client, started, customer))["status"] == "in_review"


@pytest.mark.parametrize(
    "state",
    [
        OrderStatus.AWAITING_PAYMENT,
        OrderStatus.PAID,
        OrderStatus.DONE,
        OrderStatus.CANCELED,
        OrderStatus.REJECTED,
    ],
)
async def test_other_states_cannot_be_disputed(
    client: AsyncClient, sessionmaker, customer, started, state
):
    await set_order(sessionmaker, started, status=state)

    response = await dispute(client, started, customer)

    assert response.status_code == 409
    assert error_type(response) == "order_not_disputable"
    assert (await client.get(url(started), headers=customer)).status_code == 404


async def test_an_order_is_disputed_once(client: AsyncClient, customer, provider, started):
    await dispute(client, started, customer)

    again = await dispute(client, started, provider, "Me too.")

    assert again.status_code == 409
    assert (await client.get(url(started), headers=provider)).json()["explanation"] == WHY


async def test_a_disputed_order_is_frozen_for_both(
    client: AsyncClient, customer, provider, started
):
    await dispute(client, started, customer)

    review = await client.post(f"/api/v1/orders/{started}/review", headers=provider)
    stage = await client.post(
        f"/api/v1/orders/{started}/stages", json={"title": "Late stage"}, headers=provider
    )
    link = await client.put(
        f"/api/v1/orders/{started}/destination-link",
        json={"destination_url": "https://example.com/"},
        headers=customer,
    )

    assert [review.status_code, stage.status_code, link.status_code] == [409, 409, 409]


@pytest.mark.parametrize(
    ("explanation", "kind"),
    [
        ("", "dispute_explanation_required"),
        ("   ", "dispute_explanation_required"),
        ("x" * 2001, "dispute_explanation_too_long"),
    ],
)
async def test_an_explanation_is_required(
    client: AsyncClient, customer, started, explanation, kind
):
    response = await dispute(client, started, customer, explanation)

    assert response.status_code == 422
    assert error_type(response) == kind
    assert (await get_order(client, started, customer))["status"] == "in_progress"


async def test_a_rejected_file_leaves_the_order_undisputed(
    client: AsyncClient, customer, started, storage
):
    before = set(storage.iterdir())

    infected = await dispute(client, started, customer, files=[("a.txt", EICAR, "text/plain")])
    too_many = await dispute(
        client, started, customer, files=[(f"{n}.png", PNG, "image/png") for n in range(6)]
    )

    assert error_type(infected) == "malware_detected"
    assert error_type(too_many) == "too_many_evidence_files"
    assert set(storage.iterdir()) == before
    order = await get_order(client, started, customer)
    assert (order["status"], order["evidence"]) == ("in_progress", [])


async def test_only_participants_use_the_dispute(
    client: AsyncClient, sessionmaker, customer, started
):
    stranger = await sign_up(client, sessionmaker, "customer", "x@example.com", "+380673333333")

    opened = await dispute(client, started, stranger)
    read = await client.get(url(started), headers=stranger)
    anonymous = await client.post(url(started), data={"explanation": WHY})
    unknown = await dispute(client, str(uuid.uuid4()), customer)

    assert error_type(opened) == "not_order_participant"
    assert read.status_code == 403
    assert anonymous.status_code == 401
    assert unknown.status_code == 404
