"""ADY-054: administrators manage ad categories and placement presets (FR-014, FR-114–FR-116)."""

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update
from test_orders import OFFER, REQUEST, order_body, sign_up
from test_platform_settings import staff

from adify_api.accounts.models import AccountRole
from adify_api.audit.models import AuditEntry
from adify_api.categories.defaults import DEFAULTS
from adify_api.listings.models import Listing

pytestmark = pytest.mark.anyio

PUBLIC = "/api/v1/categories"
ADMIN = "/api/v1/admin/categories"
BANNER_PRESET = {
    "formats": ["JPG", "PNG", "GIF"],
    "dimensions": [
        {"width": 728, "height": 90},
        {"width": 300, "height": 250},
        {"width": 160, "height": 600},
        {"width": 320, "height": 50},
    ],
    "max_file_size_kb": 150,
    "max_duration_seconds": None,
}


@pytest.fixture
async def admin(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.ADMINISTRATOR, "admin@example.com", "+380679990001"
    )


@pytest.fixture
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


async def publish_offer(client: AsyncClient, provider, **changes) -> dict:
    response = await client.post("/api/v1/listings/offers", json=OFFER | changes, headers=provider)
    assert response.status_code == 201, response.json()
    return response.json()


async def change(client: AsyncClient, admin, category: str, **body):
    return await client.patch(f"{ADMIN}/{category}", json=body, headers=admin)


def by_slug(response) -> dict[str, dict]:
    return {item["slug"]: item for item in response.json()}


def first_error(response) -> dict:
    return response.json()["detail"][0]


async def audit_entries(sessionmaker, action: str) -> list[AuditEntry]:
    async with sessionmaker() as session:
        return list(
            await session.scalars(
                select(AuditEntry).where(AuditEntry.action == action).order_by(AuditEntry.id)
            )
        )


# The list


async def test_anyone_reads_the_six_default_categories_in_order(client: AsyncClient):
    response = await client.get(PUBLIC)

    assert response.status_code == 200
    assert [(item["slug"], item["name"]) for item in response.json()] == [
        (item.slug.value, item.name) for item in DEFAULTS
    ]
    banners = response.json()[0]
    assert banners["active"] is True
    assert banners["preset"] == BANNER_PRESET


async def test_the_administrator_sees_how_many_listings_use_each_category(
    client: AsyncClient, admin, provider
):
    await publish_offer(client, provider)
    paused = await publish_offer(client, provider, title="A paused banner offering")
    await client.post(f"/api/v1/listings/{paused['id']}/pause", headers=provider)

    response = await client.get(ADMIN, headers=admin)

    assert response.status_code == 200
    banners = by_slug(response)["website-banners"]
    assert (banners["active_listings"], banners["listings"]) == (1, 2)
    assert by_slug(response)["stream-ads"]["listings"] == 0


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", ADMIN),
        ("POST", ADMIN),
        ("PATCH", f"{ADMIN}/stream-ads"),
        ("DELETE", f"{ADMIN}/stream-ads"),
    ],
)
async def test_only_administrators_manage_categories(
    client: AsyncClient, customer, moderator, method, path
):
    body = {"name": "Live-stream ads"} if method in ("POST", "PATCH") else None
    anonymous = await client.request(method, path, json=body)
    as_customer = await client.request(method, path, json=body, headers=customer)
    as_moderator = await client.request(method, path, json=body, headers=moderator)

    assert anonymous.status_code == 401
    assert as_customer.status_code == 403
    assert as_moderator.status_code == 403
    assert first_error(as_moderator)["type"] == "administrator_required"
    assert by_slug(await client.get(PUBLIC))["stream-ads"]["name"] == "Stream ads"


# Acceptance 1: renaming


async def test_renaming_stream_ads_changes_the_name_everywhere_but_not_the_slug(
    client: AsyncClient, admin, provider, sessionmaker
):
    stream = await publish_offer(
        client, provider, category="stream-ads", title="Your ad on a gaming stream"
    )

    response = await change(client, admin, "stream-ads", name="  Live-stream ads ")

    assert response.status_code == 200
    assert response.json()["slug"] == "stream-ads"
    assert response.json()["name"] == "Live-stream ads"
    assert by_slug(await client.get(PUBLIC))["stream-ads"]["name"] == "Live-stream ads"
    listing = (await client.get(f"/api/v1/listings/{stream['id']}")).json()
    assert listing["category"] == "stream-ads"
    # The marketplace search finds the listing by the category's new name.
    found = await client.get("/api/v1/listings", params={"q": "live-stream"})
    assert [item["id"] for item in found.json()["items"]] == [stream["id"]]
    [entry] = await audit_entries(sessionmaker, "category.renamed")
    assert (entry.target_type, entry.target_id) == ("ad_category", "stream-ads")
    assert entry.details == {"old": "Stream ads", "new": "Live-stream ads"}


async def test_a_name_another_category_has_is_refused(client: AsyncClient, admin, sessionmaker):
    response = await change(client, admin, "stream-ads", name="website BANNERS")

    assert response.status_code == 409
    assert first_error(response)["type"] == "category_name_taken"
    assert first_error(response)["loc"] == ["body", "name"]
    assert by_slug(await client.get(PUBLIC))["stream-ads"]["name"] == "Stream ads"
    assert await audit_entries(sessionmaker, "category.renamed") == []


async def test_an_unchanged_name_is_not_audited(client: AsyncClient, admin, sessionmaker):
    response = await change(client, admin, "stream-ads", name="Stream ads", active=True)

    assert response.status_code == 200
    async with sessionmaker() as session:
        assert list(await session.scalars(select(AuditEntry))) == []


@pytest.mark.parametrize(
    ("body", "kind"),
    [
        ({"name": "X"}, "string_too_short"),
        ({"name": None}, "null_not_allowed"),
        ({"active": None}, "null_not_allowed"),
        ({"slug": "streams"}, "extra_forbidden"),
        ({"preset": {"formats": ["BMP"]}}, "preset_format_unknown"),
        ({"preset": {"max_file_size_kb": 0}}, "greater_than_equal"),
        ({"preset": {"dimensions": [{"width": 0, "height": 90}]}}, "greater_than_equal"),
        ({"preset": {"bitrate": 5}}, "extra_forbidden"),
    ],
)
async def test_rejects_unusable_changes(client: AsyncClient, admin, body, kind):
    response = await change(client, admin, "website-banners", **body)

    assert response.status_code == 422
    assert first_error(response)["type"] == kind


async def test_an_unknown_category_is_not_found(client: AsyncClient, admin):
    response = await change(client, admin, "billboards", name="Billboards")

    assert response.status_code == 404
    assert first_error(response)["type"] == "category_not_found"


# Acceptance 2: placement presets


async def test_a_new_preset_applies_to_new_listings_only(
    client: AsyncClient, admin, provider, customer, sessionmaker
):
    before = await publish_offer(client, provider, title="Banner published before the change")
    assert before["preset"]["max_file_size_kb"] == 150
    chat = await client.post(f"/api/v1/listings/{before['id']}/chats", headers=customer)
    first_order = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/orders", json=order_body(), headers=provider
    )

    response = await change(
        client, admin, "website-banners", preset=BANNER_PRESET | {"max_file_size_kb": 200}
    )
    after = await publish_offer(client, provider, title="Banner published after the change")

    assert response.status_code == 200
    assert response.json()["preset"]["max_file_size_kb"] == 200
    assert after["preset"] == BANNER_PRESET | {"max_file_size_kb": 200}
    # The earlier listing and its order keep the preset they were created with ...
    kept = (await client.get(f"/api/v1/listings/{before['id']}")).json()
    assert kept["preset"]["max_file_size_kb"] == 150
    order = (
        await client.get(f"/api/v1/orders/{first_order.json()['id']}", headers=customer)
    ).json()
    assert order["requirements"]["preset"]["max_file_size_kb"] == 150
    # ... and so does an order created on that listing afterwards.
    second_order = await client.post(
        f"/api/v1/chats/{chat.json()['id']}/orders", json=order_body(), headers=provider
    )
    assert second_order.json()["requirements"]["preset"]["max_file_size_kb"] == 150
    [entry] = await audit_entries(sessionmaker, "placement_preset.changed")
    assert entry.target_id == "website-banners"
    assert entry.details["old"]["max_file_size_kb"] == 150
    assert entry.details["new"]["max_file_size_kb"] == 200


async def test_moving_a_listing_takes_the_new_categorys_current_preset(
    client: AsyncClient, admin, provider
):
    listing = await publish_offer(client, provider, category="stream-ads")
    await change(client, admin, "website-banners", preset={"formats": ["png"]})

    moved = await client.patch(
        f"/api/v1/listings/{listing['id']}", json={"category": "website-banners"}, headers=provider
    )
    untouched = await client.patch(
        f"/api/v1/listings/{listing['id']}", json={"title": "A new title only"}, headers=provider
    )

    assert moved.status_code == 200
    assert moved.json()["preset"] == {
        "formats": ["PNG"],
        "dimensions": [],
        "max_file_size_kb": None,
        "max_duration_seconds": None,
    }
    assert untouched.json()["preset"] == moved.json()["preset"]


async def test_a_category_without_limits_gives_listings_no_preset(
    client: AsyncClient, admin, provider
):
    response = await change(client, admin, "website-banners", preset={})
    listing = await publish_offer(client, provider)

    assert response.json()["preset"]["formats"] == []
    assert listing["preset"] is None


async def test_presets_are_normalized(client: AsyncClient, admin):
    response = await change(
        client,
        admin,
        "website-banners",
        preset={
            "formats": ["gif", ".JPEG", "PNG", "jpg"],
            "dimensions": [{"width": 728, "height": 90}, {"width": 728, "height": 90}],
        },
    )

    assert response.status_code == 200
    assert response.json()["preset"]["formats"] == ["JPG", "PNG", "GIF"]
    assert response.json()["preset"]["dimensions"] == [{"width": 728, "height": 90}]


# Acceptance 3: deleting or deactivating a category in use


async def test_a_category_used_by_an_active_listing_can_only_be_deactivated(
    client: AsyncClient, admin, provider, customer, sessionmaker
):
    stream = await publish_offer(client, provider, category="stream-ads")

    refused = await client.delete(f"{ADMIN}/stream-ads", headers=admin)

    assert refused.status_code == 409
    assert first_error(refused)["type"] == "category_in_use"
    assert first_error(refused)["msg"] == (
        "Stream ads is used by 1 active listing, so it cannot be deleted. Deactivate it instead."
    )
    assert "stream-ads" in by_slug(await client.get(PUBLIC))

    deactivated = await change(client, admin, "stream-ads", active=False)

    assert deactivated.status_code == 200
    assert deactivated.json()["active"] is False
    assert by_slug(await client.get(PUBLIC))["stream-ads"]["active"] is False
    # Not offered for new listings ...
    new = await client.post(
        "/api/v1/listings/requests", json=REQUEST | {"category": "stream-ads"}, headers=customer
    )
    assert new.status_code == 422
    assert first_error(new) == {
        "loc": ["body", "category"],
        "msg": "Stream ads is no longer offered for new listings. Choose another category.",
        "type": "category_inactive",
    }
    # ... while the listing that uses it keeps it, stays in the marketplace, and can be edited.
    found = await client.get("/api/v1/listings", params={"category": "stream-ads"})
    assert [item["id"] for item in found.json()["items"]] == [stream["id"]]
    edited = await client.patch(
        f"/api/v1/listings/{stream['id']}",
        json={"category": "stream-ads", "title": "Still a stream placement"},
        headers=provider,
    )
    assert edited.status_code == 200
    assert edited.json()["category"] == "stream-ads"
    [entry] = await audit_entries(sessionmaker, "category.deactivated")
    assert entry.details == {"old": True, "new": False}

    reactivated = await change(client, admin, "stream-ads", active=True)
    assert reactivated.json()["active"] is True
    assert len(await audit_entries(sessionmaker, "category.activated")) == 1


async def test_a_listing_cannot_move_into_an_inactive_category(
    client: AsyncClient, admin, provider
):
    listing = await publish_offer(client, provider)
    await change(client, admin, "stream-ads", active=False)

    response = await client.patch(
        f"/api/v1/listings/{listing['id']}",
        json={"category": "stream-ads", "title": "This title must not be saved"},
        headers=provider,
    )

    assert response.status_code == 422
    assert first_error(response)["type"] == "category_inactive"
    stored = (await client.get(f"/api/v1/listings/{listing['id']}")).json()
    assert (stored["category"], stored["title"]) == ("website-banners", OFFER["title"])


async def test_listings_that_are_no_longer_active_still_block_deletion(
    client: AsyncClient, admin, provider, sessionmaker
):
    listing = await publish_offer(client, provider, category="stream-ads")
    async with sessionmaker() as session:
        await session.execute(
            update(Listing)
            .where(Listing.category == "stream-ads")
            .values(expires_at=datetime.now(UTC) - timedelta(days=1))
        )
        await session.commit()

    response = await client.delete(f"{ADMIN}/stream-ads", headers=admin)

    assert response.status_code == 409
    assert first_error(response)["msg"] == (
        "Stream ads is used by 1 listing that is paused, expired, or deleted, so it cannot be "
        "deleted. Deactivate it instead."
    )
    assert (await client.get(f"/api/v1/listings/{listing['id']}")).status_code == 200


async def test_an_unused_category_is_deleted(client: AsyncClient, admin, sessionmaker):
    response = await client.delete(f"{ADMIN}/stream-ads", headers=admin)

    assert response.status_code == 204
    assert "stream-ads" not in by_slug(await client.get(PUBLIC))
    assert (await client.delete(f"{ADMIN}/stream-ads", headers=admin)).status_code == 404
    [entry] = await audit_entries(sessionmaker, "category.deleted")
    assert entry.details["old"]["name"] == "Stream ads"
    assert entry.details["new"] is None


async def test_the_last_active_category_stays_active(client: AsyncClient, admin):
    slugs = [item.slug.value for item in DEFAULTS]
    for slug in slugs[1:]:
        assert (await change(client, admin, slug, active=False)).status_code == 200

    deactivate = await change(client, admin, slugs[0], active=False)
    delete = await client.delete(f"{ADMIN}/{slugs[0]}", headers=admin)

    assert deactivate.status_code == delete.status_code == 409
    assert first_error(deactivate)["type"] == first_error(delete)["type"] == "last_active_category"
    assert by_slug(await client.get(PUBLIC))[slugs[0]]["active"] is True


# Adding categories


async def test_the_administrator_adds_a_category_that_listings_can_use(
    client: AsyncClient, admin, provider, sessionmaker
):
    response = await client.post(
        ADMIN,
        json={
            "name": "Podcast ads",
            "preset": {"formats": ["MP4"], "max_duration_seconds": 30},
        },
        headers=admin,
    )

    assert response.status_code == 201
    created = response.json()
    assert (created["slug"], created["position"], created["active"]) == ("podcast-ads", 7, True)
    assert (created["listings"], created["active_listings"]) == (0, 0)
    listing = await publish_offer(client, provider, category="podcast-ads")
    assert listing["preset"]["max_duration_seconds"] == 30
    assert [item["slug"] for item in (await client.get(PUBLIC)).json()][-1] == "podcast-ads"
    [entry] = await audit_entries(sessionmaker, "category.created")
    assert entry.details["new"]["name"] == "Podcast ads"


async def test_a_name_without_latin_letters_needs_a_slug(client: AsyncClient, admin):
    name = "Реклама в подкастах"
    without = await client.post(ADMIN, json={"name": name}, headers=admin)
    with_slug = await client.post(ADMIN, json={"name": name, "slug": "podcasts-ua"}, headers=admin)

    assert without.status_code == 422
    assert first_error(without)["type"] == "category_slug_required"
    assert first_error(without)["loc"] == ["body", "slug"]
    assert with_slug.status_code == 201
    assert with_slug.json()["name"] == name


@pytest.mark.parametrize(
    ("body", "status", "kind"),
    [
        ({"name": "Banners", "slug": "website-banners"}, 409, "category_slug_taken"),
        ({"name": "STREAM ADS", "slug": "streams"}, 409, "category_name_taken"),
        ({"name": "Podcasts", "slug": "Podcast Ads"}, 422, "category_slug_invalid"),
        ({"name": "Podcasts", "slug": "podcast--ads"}, 422, "category_slug_invalid"),
    ],
)
async def test_refuses_a_taken_or_unusable_slug_or_name(
    client: AsyncClient, admin, body, status, kind
):
    response = await client.post(ADMIN, json=body, headers=admin)

    assert response.status_code == status
    assert first_error(response)["type"] == kind
    assert len((await client.get(PUBLIC)).json()) == 6


async def test_an_unknown_category_is_refused_for_new_listings(client: AsyncClient, provider):
    response = await client.post(
        "/api/v1/listings/offers", json=OFFER | {"category": "billboards"}, headers=provider
    )

    assert response.status_code == 422
    assert first_error(response) == {
        "loc": ["body", "category"],
        "msg": "Choose one of the listed categories.",
        "type": "category_unknown",
    }
