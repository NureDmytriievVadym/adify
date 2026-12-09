import uuid

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adify_api.accounts.models import Account, AccountRole
from adify_api.categories.models import AdCategory
from adify_api.chats.models import Chat
from adify_api.core.security import verify_password
from adify_api.listings.models import Listing, ListingStatus
from adify_api.listings.service import locked_fields
from adify_api.moderation.models import ModerationReport, ReportReason, ReportTarget
from adify_api.orders.models import Order, OrderStatus
from adify_api.reviews.models import ParticipantReview
from adify_api.seed import (
    ACCOUNTS,
    DEFAULT_PASSWORD,
    LEGACY_REVIEW_ORDER_DETAILS,
    LISTINGS,
    ORDER_DETAILS,
    ORDERS,
    _account_id,
    _listing_id,
    _order_id,
    reset_demo_data,
    seed_demo_data,
)

pytestmark = pytest.mark.anyio


async def counts(sessionmaker: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    async with sessionmaker() as session:
        accounts = await session.scalar(select(func.count()).select_from(Account))
        listings = await session.scalar(select(func.count()).select_from(Listing))
    return accounts or 0, listings or 0


async def test_creates_demo_accounts_and_listings(sessionmaker):
    result = await seed_demo_data(sessionmaker)

    assert result.accounts_created == len(ACCOUNTS) == 8
    assert result.listings_created == len(LISTINGS) == 13
    assert await counts(sessionmaker) == (8, 13)

    async with sessionmaker() as session:
        customers = await session.scalars(
            select(Account).where(Account.role == AccountRole.CUSTOMER)
        )
        providers = await session.scalars(
            select(Account).where(Account.role == AccountRole.PROVIDER)
        )
        listing = await session.get(Listing, _listing_id("banners-journal"))
    assert len(list(customers)) == 3
    assert len(list(providers)) == 3
    assert listing is not None
    assert listing.specs
    # FR-115: demo listings copy their category's placement preset like any new listing.
    assert listing.preset["max_file_size_kb"] == 150


async def test_restores_a_deleted_default_category_the_demo_listings_need(sessionmaker):
    async with sessionmaker() as session:
        await session.execute(delete(AdCategory).where(AdCategory.slug == "stream-ads"))
        await session.commit()

    await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        restored = await session.get(AdCategory, "stream-ads")
        positions = list(await session.scalars(select(AdCategory.position)))
    assert restored is not None and restored.name == "Stream ads"
    assert len(positions) == len(set(positions)) == 6


async def test_seeds_staff_accounts_for_administration_and_moderation(sessionmaker):
    await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        admins = list(
            await session.scalars(select(Account).where(Account.role == AccountRole.ADMINISTRATOR))
        )
        moderators = list(
            await session.scalars(select(Account).where(Account.role == AccountRole.MODERATOR))
        )

    assert [admin.email for admin in admins] == ["admin@demo.adify.app"]
    assert admins[0].email_verified and admins[0].phone_verified
    assert [moderator.email for moderator in moderators] == ["moderator@demo.adify.app"]
    assert moderators[0].email_verified and moderators[0].phone_verified


async def test_demo_accounts_can_sign_in_with_the_documented_password(client, sessionmaker):
    await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        account = await session.scalar(select(Account).where(Account.email == ACCOUNTS[0].email))
        other = await session.scalar(select(Account).where(Account.email == ACCOUNTS[3].email))

    assert account is not None and other is not None
    assert verify_password(DEFAULT_PASSWORD, account.password_hash)
    assert verify_password(DEFAULT_PASSWORD, other.password_hash)
    assert account.password_hash != other.password_hash
    for email, role in (
        ("admin@demo.adify.app", AccountRole.ADMINISTRATOR),
        ("moderator@demo.adify.app", AccountRole.MODERATOR),
    ):
        response = await client.post(
            "/api/v1/auth/sign-in",
            json={"email": email, "password": DEFAULT_PASSWORD},
        )
        assert response.status_code == 200
        assert response.json()["account"]["role"] == role


async def test_seeding_twice_is_idempotent(sessionmaker):
    await seed_demo_data(sessionmaker)

    second = await seed_demo_data(sessionmaker)

    assert second.accounts_created == 0
    assert second.listings_created == 0
    assert second.accounts_existing == 8
    assert second.listings_existing == 13
    assert await counts(sessionmaker) == (8, 13)


async def test_reset_recreates_only_demo_rows(sessionmaker):
    async with sessionmaker() as session:
        session.add(
            Account(
                id=uuid.uuid4(),
                display_name="Real User",
                email="real@example.com",
                phone="+380671239999",
                password_hash="x",
                role=AccountRole.CUSTOMER,
            )
        )
        await session.commit()
    await seed_demo_data(sessionmaker)

    result = await seed_demo_data(sessionmaker, reset=True)

    assert result.accounts_removed == 8
    assert result.listings_removed == 13
    assert result.accounts_created == 8
    assert result.listings_created == 13
    assert await counts(sessionmaker) == (9, 13)
    async with sessionmaker() as session:
        assert await session.scalar(select(Account).where(Account.email == "real@example.com"))


async def test_reset_without_demo_data_is_a_no_op(sessionmaker):
    result = await reset_demo_data(sessionmaker)

    assert result.accounts_removed == 0
    assert result.listings_removed == 0
    assert await counts(sessionmaker) == (0, 0)


async def test_fixed_ids_keep_listings_attached_to_the_same_owner(sessionmaker):
    await seed_demo_data(sessionmaker)
    async with sessionmaker() as session:
        account = await session.scalar(select(Account).where(Account.email == ACCOUNTS[3].email))
        listing = await session.scalar(select(Listing).where(Listing.title.like("Your brand,%")))

    assert account is not None and listing is not None
    assert account.id == _account_id("digital-daily")
    assert listing.owner_id == account.id


async def test_an_active_demo_order_locks_one_listing_category(sessionmaker):
    result = await seed_demo_data(sessionmaker)
    again = await seed_demo_data(sessionmaker)

    assert result.orders_created == len(ORDERS) == 3
    assert again.orders_created == 0
    assert again.orders_existing == 3
    async with sessionmaker() as session:
        order = await session.scalar(select(Order).where(Order.status == OrderStatus.IN_PROGRESS))
        locked = await session.get(Listing, _listing_id("banners-journal"))
        open_ = await session.get(Listing, _listing_id("app-discovery"))
        assert order is not None and locked is not None and open_ is not None
        assert order.status == OrderStatus.IN_PROGRESS
        assert order.listing_id == locked.id
        assert order.provider_id == locked.owner_id == _account_id("digital-daily")
        assert order.customer_id == _account_id("olena")
        assert await locked_fields(session, locked) == ["category"]
        assert await locked_fields(session, open_) == []


async def test_reset_removes_demo_reviews_and_orders_before_their_listings(sessionmaker):
    await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        session.add(
            ModerationReport(
                author_id=_account_id("olena"),
                target_type=ReportTarget.ACCOUNT,
                target_id=_account_id("digital-daily"),
                reason=ReportReason.FRAUD,
                description="Demo report",
            )
        )
        await session.commit()

    removed = await reset_demo_data(sessionmaker)

    assert removed.orders_removed == 3
    async with sessionmaker() as session:
        assert await session.scalar(select(func.count()).select_from(Chat)) == 0
        assert await session.scalar(select(func.count()).select_from(Order)) == 0
        assert await session.scalar(select(func.count()).select_from(ParticipantReview)) == 0
        assert await session.scalar(select(func.count()).select_from(ModerationReport)) == 0


async def test_participant_review_scenarios_are_ready_and_idempotent(sessionmaker):
    await seed_demo_data(sessionmaker)
    published_order_id = _order_id("review-report-demo")
    async with sessionmaker() as session:
        published_order = await session.get(Order, published_order_id)
        assert published_order is not None
        chat_id = published_order.chat_id
        assert chat_id is not None
        published_order.details = LEGACY_REVIEW_ORDER_DETAILS
        published_order.chat_id = None
        await session.commit()
    second = await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        completed = list(
            await session.scalars(select(Order).where(Order.status == OrderStatus.DONE))
        )
        reviews = list(await session.scalars(select(ParticipantReview)))
        chats = list(await session.scalars(select(Chat)))

    assert len(completed) == 2
    assert [chat.id for chat in chats] == [chat_id]
    assert chats[0].customer_id == _account_id("olena")
    assert chats[0].provider_id == _account_id("digital-daily")
    assert all(order.chat_id == chat_id for order in completed)
    assert all(order.completed_at is not None for order in completed)
    assert len({order.details for order in completed}) == 2
    assert any("Review practice order" in order.details for order in completed)
    assert any("published review" in order.details for order in completed)
    assert (
        next(order for order in completed if order.id == published_order_id).details
        == (ORDER_DETAILS["review-report-demo"])
    )
    assert len(reviews) == 1
    assert reviews[0].rating == 4
    assert reviews[0].target_id == _account_id("digital-daily")
    assert second.orders_created == 0


async def test_one_demo_listing_is_expired_and_the_rest_are_active(sessionmaker):
    await seed_demo_data(sessionmaker)

    async with sessionmaker() as session:
        listings = list(await session.scalars(select(Listing)))
    statuses = {listing.id: listing.status for listing in listings}

    assert statuses.pop(_listing_id("articles-newsletter")) == ListingStatus.EXPIRED
    assert set(statuses.values()) == {ListingStatus.ACTIVE}
    expired = next(item for item in listings if item.id == _listing_id("articles-newsletter"))
    assert expired.owner_id == _account_id("digital-daily")
    assert expired.paused_at is not None
