import io
import struct
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from conftest import verify_contacts
from httpx import AsyncClient
from PIL import Image
from sqlalchemy import select, update

from adify_api.core.config import get_settings
from adify_api.core.malware import EICAR
from adify_api.orders.models import Order, OrderStatus
from adify_api.payments.models import Payment

pytestmark = pytest.mark.anyio

EXPIRY = (datetime.now(UTC).date() + timedelta(days=30)).isoformat()


def offer(category: str) -> dict:
    return {
        "category": category,
        "title": "Your brand on a design journal",
        "description": "A display banner placement on an independent design journal.",
        "price_uah": "3500.00",
        "delivery_days": 5,
        "expiry_date": EXPIRY,
        "specs": [],
    }


def image(width=728, height=90, kind="PNG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buffer, kind)
    return buffer.getvalue()


def box(kind: str, body: bytes) -> bytes:
    return struct.pack(">I4s", 8 + len(body), kind.encode()) + body


def mp4(seconds=15, width=1920, height=1080, codec="avc1") -> bytes:
    """The smallest container with the boxes the checks read."""
    mvhd = box("mvhd", bytes(12) + struct.pack(">II", 1000, seconds * 1000) + bytes(80))
    tkhd = box("tkhd", bytes(76) + struct.pack(">II", width << 16, height << 16))
    stsd = box("stsd", struct.pack(">II", 0, 1) + struct.pack(">I4s", 16, codec.encode()))
    mdia = box("mdia", box("minf", box("stbl", stsd)))
    return box("ftyp", b"isom" + bytes(4)) + box("moov", mvhd + box("trak", tkhd + mdia))


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(get_settings(), "storage_dir", str(tmp_path))
    return tmp_path


async def sign_up(client: AsyncClient, sessionmaker, role: str, email: str, phone: str):
    body = {
        "display_name": f"Test {role} {phone[-2:]}",
        "email": email,
        "phone": phone,
        "role": role,
        "password": "secret123",
    }
    assert (await client.post("/api/v1/accounts", json=body)).status_code == 201
    await verify_contacts(sessionmaker, email)
    tokens = await client.post(
        "/api/v1/auth/sign-in", json={"email": email, "password": "secret123"}
    )
    return {"Authorization": f"Bearer {tokens.json()['access_token']}"}


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


async def make_order(client, customer, provider, category="website-banners") -> dict:
    listing = await client.post("/api/v1/listings/offers", json=offer(category), headers=provider)
    assert listing.status_code == 201, listing.text
    chat = await client.post(f"/api/v1/listings/{listing.json()['id']}/chats", headers=customer)
    response = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/orders",
        json={"details": "Homepage banner for two weeks.", "price_uah": "3000"},
        headers=provider,
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
async def order(client, customer, provider) -> dict:
    return await make_order(client, customer, provider)


async def upload(client, order, headers, data=None, filename="banner.png", text=None):
    return await client.post(
        f"/api/v1/orders/{order['id']}/creatives",
        files={"file": (filename, data)} if data is not None else None,
        data={"text": text} if text is not None else None,
        headers=headers,
    )


def checks(response) -> dict[str, dict]:
    return {item["name"]: item for item in response.json()["report"]}


def failed(response) -> list[str]:
    return [item["name"] for item in response.json()["report"] if not item["passed"]]


@pytest.mark.parametrize(
    ("category", "required"),
    [
        ("website-banners", True),
        ("social-media-posts", True),
        ("stream-ads", True),
        ("in-app-mobile-ads", True),
        ("sponsored-articles", False),
        ("video-integrations", False),
    ],
)
async def test_which_orders_require_a_creative(client, customer, provider, category, required):
    order = await make_order(client, customer, provider, category)

    assert order["requirements"]["requires_creatives"] is required
    assert order["creatives"] == []


async def test_a_valid_banner_is_stored_with_its_report(client, customer, order, storage):
    data = image()

    response = await upload(client, order, customer, data)

    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] is True
    assert failed(response) == []
    assert checks(response)["dimensions"]["actual"] == "728×90 px"
    assert checks(response)["file_size"]["allowed"] == "≤ 150 KB"
    [creative] = body["order"]["creatives"]
    assert creative["version"] == 1
    assert creative["content_type"] == "image/png"
    assert (creative["width"], creative["height"]) == (728, 90)
    assert creative["report"] == body["report"]
    assert (storage / creative["id"]).read_bytes() == data


async def test_the_report_names_actual_and_allowed_values(client, customer, order, storage):
    response = await upload(client, order, customer, image(800, 600))

    assert response.status_code == 200
    assert response.json()["accepted"] is False
    assert failed(response) == ["dimensions"]
    report = checks(response)["dimensions"]
    assert report["actual"] == "800×600 px"
    assert "728×90" in report["allowed"] and "300×250" in report["allowed"]
    assert response.json()["order"]["creatives"] == []
    assert list(storage.iterdir()) == []


async def test_the_type_comes_from_the_content_not_the_name(client, customer, order):
    webp = await upload(client, order, customer, image(kind="WEBP"), "banner.png")
    text = await upload(client, order, customer, b"just words", "banner.png")
    binary = await upload(client, order, customer, b"\x00\x01\x02", "banner.png")

    assert checks(webp)["file_type"]["actual"] == "WEBP"
    assert checks(text)["file_type"]["actual"] == "TXT"
    assert checks(binary)["file_type"]["actual"] == "unrecognized"
    for response in (webp, text, binary):
        assert "file_type" in failed(response)


async def test_a_file_over_the_preset_size_is_rejected(client, customer, order):
    response = await upload(client, order, customer, image() + bytes(150 * 1024))

    assert failed(response) == ["file_size"]
    assert checks(response)["file_size"]["allowed"] == "≤ 150 KB"


async def test_a_broken_image_is_rejected(client, customer, order):
    response = await upload(client, order, customer, image()[:40])

    assert failed(response) == ["image"]


async def test_malware_is_rejected(client, customer, order, storage):
    response = await upload(client, order, customer, EICAR, "file.png")

    assert response.json()["accepted"] is False
    assert failed(response) == ["malware"]
    assert list(storage.iterdir()) == []


@pytest.mark.parametrize(
    ("data", "broken"),
    [
        (mp4(), []),
        (mp4(seconds=31), ["duration"]),
        (mp4(width=1280, height=720), ["dimensions"]),
        (mp4(codec="hvc1"), ["codec"]),
        (box("ftyp", b"isom" + bytes(4)), ["video"]),
    ],
)
async def test_videos_are_checked(client, customer, provider, data, broken):
    order = await make_order(client, customer, provider, "stream-ads")

    response = await upload(client, order, customer, data, "spot.mp4")

    assert failed(response) == broken


async def test_a_social_caption_has_limits_and_may_use_emoji(client, customer, provider):
    order = await make_order(client, customer, provider, "social-media-posts")
    picture = image(1080, 1080)

    emoji = await upload(client, order, customer, picture, text="Summer sale \U0001f31e #sun")
    long = await upload(client, order, customer, picture, text="a " * 1101)
    tags = await upload(client, order, customer, picture, text=" ".join(["#ad"] * 31))

    assert emoji.json()["accepted"] is True
    assert failed(long) == ["text_length"]
    assert failed(tags) == ["hashtags"]
    assert checks(tags)["hashtags"]["actual"] == "31"


@pytest.mark.parametrize(
    "text",
    [
        "Sale \U0001f31e today",
        "Sale!!!! today",
        "Sa​le",
        "Sale ‮ today",
        "Sale\ttoday",
    ],
)
async def test_forbidden_characters_are_rejected(client, customer, order, text):
    response = await upload(client, order, customer, image(), text=text)

    assert failed(response) == ["characters"]


async def test_the_administrators_words_apply(client, sessionmaker, customer, order):
    from adify_api.validation_rules.models import ProhibitedWord

    async with sessionmaker() as session:
        session.add(ProhibitedWord(word="casino", created_at=datetime.now(UTC)))
        await session.commit()

    response = await upload(client, order, customer, image(), text="Best Casino in town")

    assert failed(response) == ["content_rules"]
    assert "casino" in checks(response)["content_rules"]["actual"]


async def test_text_alone_needs_a_category_that_accepts_text(client, customer, provider, order):
    banner = await upload(client, order, customer, text="Only words")
    article = await make_order(client, customer, provider, "sponsored-articles")
    accepted = await upload(client, article, customer, text="Our story, told simply.")

    assert failed(banner) == ["file_type"]
    assert accepted.json()["accepted"] is True
    assert accepted.json()["order"]["creatives"][0]["url"] is None


async def test_a_validated_creative_unblocks_the_start(client, sessionmaker, customer, order):
    async with sessionmaker() as session:
        await session.execute(update(Order).values(status=OrderStatus.PAID))
        await session.commit()
    url = f"/api/v1/orders/{order['id']}"
    blocked = (await client.get(url, headers=customer)).json()

    await upload(client, order, customer, image())
    ready = (await client.get(url, headers=customer)).json()

    assert blocked["work_start_blocker"] == "No validated creative"
    assert ready["work_start_blocker"] is None


async def test_versions_grow_and_only_order_participants_download(
    client, sessionmaker, customer, provider, order
):
    original = image()
    await upload(client, order, customer, original, filename="private-banner.png")
    second = await upload(client, order, customer, image(300, 250))
    creatives = second.json()["order"]["creatives"]
    assert [item["version"] for item in creatives] == [1, 2]
    original_url = creatives[0]["url"]
    owner_url = f"/api/v1/orders/{order['id']}"
    before = await client.get(owner_url, headers=customer)
    assert before.status_code == 200

    outsider = await sign_up(client, sessionmaker, "customer", "other@example.com", "+380673333333")
    other_order = await make_order(client, outsider, provider)
    denied = await client.get(original_url, headers=outsider)
    wrong_order = await client.get(
        original_url.replace(order["id"], other_order["id"]), headers=outsider
    )

    assert denied.status_code == 403
    assert denied.json()["detail"][0]["type"] == "not_order_participant"
    assert wrong_order.status_code == 404
    assert wrong_order.json()["detail"][0]["type"] == "creative_not_found"
    for response in (denied, wrong_order):
        assert set(response.json()) == {"detail"}
        assert "private-banner.png" not in response.text
        assert "content-disposition" not in response.headers

    for headers in (customer, provider):
        download = await client.get(original_url, headers=headers)
        assert download.status_code == 200
        assert download.content == original
        assert download.headers["content-disposition"].startswith("attachment")
        assert download.headers["x-content-type-options"] == "nosniff"
    assert (await client.get(original_url)).status_code == 401
    for current, headers, expected in (
        (order, customer, before.json()["creatives"]),
        (other_order, outsider, []),
    ):
        read = await client.get(f"/api/v1/orders/{current['id']}", headers=headers)
        assert read.status_code == 200
        assert read.json()["creatives"] == expected
        assert read.json()["status"] == current["status"]
        assert read.json()["refunds"] == []
    async with sessionmaker() as session:
        assert (await session.scalars(select(Payment.id))).first() is None


async def test_only_the_customer_uploads(client, sessionmaker, provider, order):
    stranger = await sign_up(client, sessionmaker, "customer", "x@example.com", "+380673333333")

    by_provider = await upload(client, order, provider, image())
    by_stranger = await upload(client, order, stranger, image())

    assert by_provider.status_code == 403
    assert by_provider.json()["detail"][0]["type"] == "not_order_customer"
    assert by_stranger.json()["detail"][0]["type"] == "not_order_participant"


@pytest.mark.parametrize(
    "closed",
    [
        OrderStatus.IN_PROGRESS,
        OrderStatus.IN_REVIEW,
        OrderStatus.DISPUTED,
        OrderStatus.DONE,
        OrderStatus.CANCELED,
        OrderStatus.REJECTED,
    ],
)
async def test_uploads_close_when_work_starts(client, sessionmaker, customer, order, closed):
    async with sessionmaker() as session:
        await session.execute(update(Order).values(status=closed))
        await session.commit()

    response = await upload(client, order, customer, image())
    fetched = await client.get(f"/api/v1/orders/{order['id']}", headers=customer)

    assert response.status_code == 409
    assert response.json()["detail"][0]["type"] == "creative_upload_closed"
    assert fetched.json()["creative_upload_allowed"] is False


async def test_empty_uploads_and_unknown_ids(client, customer, order):
    nothing = await upload(client, order, customer)
    empty = await upload(client, order, customer, b"")
    missing = await client.get(
        f"/api/v1/orders/{order['id']}/creatives/{uuid.uuid4()}/file", headers=customer
    )

    assert nothing.json()["detail"][0]["type"] == "creative_empty"
    assert empty.json()["detail"][0]["type"] == "creative_file_empty"
    assert missing.status_code == 404


async def test_an_order_holds_at_most_ten_creatives(client, customer, order):
    statuses = [(await upload(client, order, customer, image())).status_code for _ in range(11)]

    assert statuses == [200] * 10 + [409]
