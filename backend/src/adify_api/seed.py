"""Development-only demo data: eight accounts, thirteen listings, and three orders.

Run inside the backend container while the development stack is up:

    just seed
    just seed --reset

Re-running is safe: accounts are matched by email and listings by a deterministic
UUID, so existing demo rows are left untouched. ``--reset`` removes only rows this
script created (accounts with ``@demo.adify.app`` emails, their listings and orders,
their participant reviews and moderation reports, and audit entries of demo accounts).

The administrator account opens the platform settings at /admin/settings (FR-113), the ad
categories and placement presets at /admin/categories (FR-114, FR-115), the prohibited
words and characters at /admin/validation (FR-121, FR-122), staff accounts at
/admin/staff (ADY-052), and the audit log at /admin/audit (ADY-039). The demo
administrator is a local shortcut; a real deployment creates its first administrator
with `python -m adify_api.bootstrap_admin`.

Includes a chat with an in-progress order (FR-017) and two completed review orders
(ADY-034), one with a published review.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import Uuid, column, delete, inspect, or_, select, table
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from adify_api.accounts.models import Account, AccountBan, AccountRole
from adify_api.accounts.profile_slugs import next_profile_slug
from adify_api.audit.models import AuditEntry
from adify_api.auth.models import RefreshToken
from adify_api.categories.defaults import DefaultCategory, default_category
from adify_api.categories.models import AdCategory
from adify_api.categories.service import preset_copy
from adify_api.chats.models import Chat
from adify_api.core.config import get_settings
from adify_api.core.db import get_sessionmaker
from adify_api.core.public_ids import compact_uuid
from adify_api.core.security import hash_password
from adify_api.listings.expiry import expiry_date, expiry_moment
from adify_api.listings.models import Listing, ListingAttachment, ListingType
from adify_api.notifications.models import Notification
from adify_api.orders.models import Order, OrderStatus
from adify_api.orders.service import requirements_snapshot
from adify_api.platform_settings.service import current_settings
from adify_api.reviews.models import ParticipantReview
from adify_api.verification.models import VerificationCode

DEFAULT_PASSWORD = "AdifyDemo123"
DEMO_DOMAIN = "demo.adify.app"
DEMO_NAMESPACE = uuid.UUID("d3f4a6b2-6c1e-4f2a-9b8d-7e5c1a2b3c4d")


@dataclass(frozen=True)
class DemoAccount:
    key: str
    display_name: str
    email: str
    phone: str
    role: AccountRole


@dataclass(frozen=True)
class DemoListing:
    key: str
    owner: str
    type: ListingType
    category: DefaultCategory
    title: str
    description: str
    price: str
    delivery_days: int | None = None
    specs: tuple[tuple[str, str], ...] = ()
    # Published one lifetime plus ten days ago and paused shortly before it expired.
    expired: bool = False


@dataclass(frozen=True)
class DemoOrder:
    key: str
    listing: str
    customer: str
    provider: str
    status: OrderStatus


@dataclass
class SeedResult:
    accounts_created: int = 0
    accounts_existing: int = 0
    listings_created: int = 0
    listings_existing: int = 0
    orders_created: int = 0
    orders_existing: int = 0
    accounts_removed: int = 0
    listings_removed: int = 0
    orders_removed: int = 0
    accounts: list[Account] = field(default_factory=list)


ACCOUNTS: tuple[DemoAccount, ...] = (
    DemoAccount(
        "olena",
        "Olena Marchenko",
        f"olena.marchenko@{DEMO_DOMAIN}",
        "+380501110001",
        AccountRole.CUSTOMER,
    ),
    DemoAccount(
        "andrii",
        "Andrii Bondar",
        f"andrii.bondar@{DEMO_DOMAIN}",
        "+380501110002",
        AccountRole.CUSTOMER,
    ),
    DemoAccount(
        "tetiana",
        "Tetiana Shevchenko",
        f"tetiana.shevchenko@{DEMO_DOMAIN}",
        "+380501110003",
        AccountRole.CUSTOMER,
    ),
    DemoAccount(
        "digital-daily",
        "Digital Daily",
        f"digital.daily@{DEMO_DOMAIN}",
        "+380501110101",
        AccountRole.PROVIDER,
    ),
    DemoAccount(
        "sofiia",
        "Sofiia K.",
        f"sofiia.k@{DEMO_DOMAIN}",
        "+380501110102",
        AccountRole.PROVIDER,
    ),
    DemoAccount(
        "pocket-studio",
        "Pocket Studio",
        f"pocket.studio@{DEMO_DOMAIN}",
        "+380501110103",
        AccountRole.PROVIDER,
    ),
    DemoAccount(
        "moderator",
        "Demo Moderator",
        f"moderator@{DEMO_DOMAIN}",
        "+380501110201",
        AccountRole.MODERATOR,
    ),
    DemoAccount(
        "admin",
        "Adify Admin",
        f"admin@{DEMO_DOMAIN}",
        "+380501110901",
        AccountRole.ADMINISTRATOR,
    ),
)

LISTINGS: tuple[DemoListing, ...] = (
    DemoListing(
        "banners-journal",
        "digital-daily",
        ListingType.OFFER,
        DefaultCategory.WEBSITE_BANNERS,
        "Your brand, front and centre on a design journal",
        "A display banner placement on an independent design journal read by "
        "designers and creative teams. We agree the publication week and the exact "
        "pages before work starts, so you know where your brand will appear.",
        "3500.00",
        5,
        (
            ("File formats", "JPG, PNG, or GIF"),
            ("Dimensions", "300 × 250 px or 728 × 90 px"),
            ("Maximum file size", "150 KB"),
            ("Animation", "Up to 15 seconds"),
            ("Alt text", "Up to 100 characters, no emoji"),
        ),
    ),
    DemoListing(
        "banners-homeware",
        "olena",
        ListingType.REQUEST,
        DefaultCategory.WEBSITE_BANNERS,
        "Looking for banner placements on home and lifestyle sites",
        "We are launching a small homeware collection and want two weeks of banner "
        "coverage on Ukrainian home, lifestyle, or interior websites. Share your "
        "audience, available formats, and the earliest start date.",
        "4500.00",
        7,
        (("Formats", "JPG or PNG"), ("Preferred sizes", "728 × 90 px, 300 × 250 px")),
    ),
    DemoListing(
        "articles-slow-edit",
        "sofiia",
        ListingType.OFFER,
        DefaultCategory.SPONSORED_ARTICLES,
        "A sponsored story in The Slow Edit",
        "An editorial feature on our slow-living blog, written by our editor with "
        "your input. The article stays online indefinitely and is shared with our "
        "newsletter audience. We agree the angle and images before writing begins.",
        "5200.00",
        10,
        (
            ("Article length", "1,000–3,000 characters"),
            ("Headline", "Up to 100 characters, no emoji"),
            ("Images", "Up to 5 JPG or PNG files, 2 MB each"),
            ("Links", "Up to 3"),
        ),
    ),
    DemoListing(
        "articles-b2b",
        "andrii",
        ListingType.REQUEST,
        DefaultCategory.SPONSORED_ARTICLES,
        "B2B software story looking for a business publication",
        "We build inventory software for small retailers and want a sponsored "
        "article in a Ukrainian business or retail publication. We can provide a "
        "case study, product screenshots, and a technical reviewer.",
        "7000.00",
        14,
        (("Topic", "Retail operations"), ("Tone", "Practical, no hype")),
    ),
    DemoListing(
        "social-everyday",
        "sofiia",
        ListingType.OFFER,
        DefaultCategory.SOCIAL_MEDIA_POSTS,
        "An Instagram post for brands with a little more soul",
        "A thoughtfully styled Instagram post for a lifestyle, home, or independent "
        "brand. We agree on the concept, caption, and publication date before work "
        "begins. The post stays in the feed as a permanent placement.",
        "2400.00",
        3,
        (
            ("Image formats", "JPG or PNG, up to 8 MB"),
            ("Aspect ratio", "1:1, 4:5, or 9:16"),
            ("Caption", "Up to 2,200 characters; emoji allowed"),
            ("Hashtags", "Up to 30"),
        ),
    ),
    DemoListing(
        "social-coffee",
        "tetiana",
        ListingType.REQUEST,
        DefaultCategory.SOCIAL_MEDIA_POSTS,
        "Launch posts for a specialty coffee subscription",
        "We need three consecutive Instagram posts introducing our coffee "
        "subscription to a Ukrainian audience aged 22–40. We will supply the bag "
        "design, product photos, and the launch offer.",
        "3600.00",
        6,
        (("Posts", "3"), ("Formats", "JPG or PNG"), ("Caption tone", "Warm and simple")),
    ),
    DemoListing(
        "video-creator",
        "pocket-studio",
        ListingType.OFFER,
        DefaultCategory.VIDEO_INTEGRATIONS,
        "A natural YouTube integration, made for your brand",
        "A scripted 60-second brand integration inside a technology review video. "
        "We share the draft script for approval, then film and publish. The video "
        "remains available on the channel after publication.",
        "9000.00",
        12,
        (
            ("Integration length", "30–120 seconds"),
            ("Script", "Up to 3,000 characters"),
            ("Reference video", "Optional MP4, up to 500 MB"),
        ),
    ),
    DemoListing(
        "video-saas",
        "andrii",
        ListingType.REQUEST,
        DefaultCategory.VIDEO_INTEGRATIONS,
        "SaaS walkthrough for a YouTube product review",
        "We want a short walkthrough of our inventory dashboard inside a YouTube "
        "review of small-business tools. We can give a demo account and a list of "
        "talking points; editorial control stays with the creator.",
        "6500.00",
        18,
        (("Length", "45–90 seconds"), ("Language", "Ukrainian or English")),
    ),
    DemoListing(
        "stream-overlay",
        "pocket-studio",
        ListingType.OFFER,
        DefaultCategory.STREAM_ADS,
        "Bring your brand into the live conversation",
        "A stream overlay and a spoken brand mention during a live gaming "
        "broadcast. We agree the placement, the mention script, and the stream "
        "date in advance. The overlay is visible for the whole agreed segment.",
        "1800.00",
        4,
        (
            ("Overlay", "PNG, 1920 × 1080 or 728 × 90 px"),
            ("Maximum file size", "1 MB"),
            ("Spoken mention", "Up to 500 characters"),
            ("Duration", "15, 30, or 60 seconds"),
        ),
    ),
    DemoListing(
        "stream-boardgames",
        "olena",
        ListingType.REQUEST,
        DefaultCategory.STREAM_ADS,
        "Board-game publisher looking for two live stream slots",
        "We publish family board games and want two live placements in Ukrainian "
        "gaming or family streamer channels. We will provide the overlay artwork "
        "and a short mention script.",
        "2200.00",
        9,
        (("Slots", "2"), ("Overlay format", "PNG, 1920 × 1080 px")),
    ),
    DemoListing(
        "app-discovery",
        "digital-daily",
        ListingType.OFFER,
        DefaultCategory.IN_APP_MOBILE_ADS,
        "A little screen space for your next big idea",
        "An in-app advertising placement in a reading and discovery app. Choose a "
        "banner, an interstitial, or a short video; we agree the placement and the "
        "campaign window before the assets are handed over.",
        "2800.00",
        5,
        (
            ("Banner", "320 × 50 or 300 × 250 px; up to 150 KB"),
            ("Interstitial", "1080 × 1920 px; up to 1 MB"),
            ("Video", "MP4 H.264, up to 30 seconds and 10 MB"),
        ),
    ),
    DemoListing(
        "articles-newsletter",
        "digital-daily",
        ListingType.OFFER,
        DefaultCategory.SPONSORED_ARTICLES,
        "A sponsored story in our weekly design newsletter",
        "A sponsored story in the Digital Daily newsletter, sent every Friday to readers "
        "who work in design and product. This summer campaign slot has ended; the listing "
        "is kept to show how an expired listing looks.",
        "1900.00",
        7,
        (("Length", "Up to 600 words"), ("Images", "One JPG or PNG, 1200 × 630 px")),
        expired=True,
    ),
    DemoListing(
        "app-fitness",
        "tetiana",
        ListingType.REQUEST,
        DefaultCategory.IN_APP_MOBILE_ADS,
        "Fitness app wants a two-week in-app campaign",
        "We are promoting a training-plan subscription inside a Ukrainian fitness "
        "or habit-tracking app. We prefer a 300 × 250 banner and can supply three "
        "creative variants for testing.",
        "3900.00",
        8,
        (("Format", "300 × 250 px PNG"), ("Duration", "Two weeks")),
    ),
)


# Locks the category of "banners-journal" so the FR-017 edit rule can be demonstrated.
ORDERS: tuple[DemoOrder, ...] = (
    DemoOrder(
        "banners-journal-olena",
        "banners-journal",
        "olena",
        "digital-daily",
        OrderStatus.IN_PROGRESS,
    ),
    DemoOrder(
        "review-demo",
        "banners-journal",
        "olena",
        "digital-daily",
        OrderStatus.DONE,
    ),
    # Preserve the deterministic order ID from earlier demo data.
    DemoOrder(
        "review-report-demo",
        "banners-journal",
        "olena",
        "digital-daily",
        OrderStatus.DONE,
    ),
)

ORDER_DETAILS = {
    "review-demo": "Review practice order — leave a review as Customer or Provider (ADY-034).",
    "review-report-demo": "Completed demo order with a published review (ADY-034).",
}
LEGACY_REVIEW_ORDER_DETAILS = (
    "Moderation practice order — includes a published review to report or remove (ADY-035/037)."
)


class SeedError(RuntimeError):
    """The database contains a conflicting row the script will not overwrite."""


def _account_id(key: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, f"account:{key}")


def _listing_id(key: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, f"listing:{key}")


def _order_id(key: str) -> uuid.UUID:
    return uuid.uuid5(DEMO_NAMESPACE, f"order:{key}")


async def _demo_accounts(session: AsyncSession) -> list[Account]:
    emails = [account.email for account in ACCOUNTS]
    return list(await session.scalars(select(Account).where(Account.email.in_(emails))))


async def reset_demo_data(
    sessionmaker: async_sessionmaker[AsyncSession],
) -> SeedResult:
    """Remove only the demo accounts, their listings and orders; other rows are untouched."""
    result = SeedResult()
    async with sessionmaker() as session:
        accounts = await _demo_accounts(session)
        if not accounts:
            await session.commit()
            return result
        account_ids = [account.id for account in accounts]
        listing_ids = list(
            await session.scalars(select(Listing.id).where(Listing.owner_id.in_(account_ids)))
        )
        order_ids = list(
            await session.scalars(
                select(Order.id).where(
                    or_(
                        Order.listing_id.in_(listing_ids),
                        Order.customer_id.in_(account_ids),
                        Order.provider_id.in_(account_ids),
                    )
                )
            )
        )
        await session.execute(
            delete(ParticipantReview).where(
                or_(
                    ParticipantReview.order_id.in_(order_ids),
                    ParticipantReview.author_id.in_(account_ids),
                    ParticipantReview.target_id.in_(account_ids),
                )
            )
        )
        table_names = await session.run_sync(
            lambda sync_session: inspect(sync_session.connection()).get_table_names()
        )
        if "moderation_reports" in table_names:
            report_columns = await session.run_sync(
                lambda sync_session: {
                    column["name"]
                    for column in inspect(sync_session.connection()).get_columns(
                        "moderation_reports"
                    )
                }
            )
            if "author_id" not in report_columns:
                raise SeedError(
                    "Cannot reset demo accounts: moderation_reports has no author_id column."
                )
            reports = table("moderation_reports", column("author_id", Uuid()))
            await session.execute(delete(reports).where(reports.c.author_id.in_(account_ids)))
        if order_ids:
            await session.execute(delete(Order).where(Order.id.in_(order_ids)))
        if listing_ids:
            await session.execute(
                delete(ListingAttachment).where(ListingAttachment.listing_id.in_(listing_ids))
            )
            await session.execute(delete(Listing).where(Listing.id.in_(listing_ids)))
        await session.execute(delete(Notification).where(Notification.account_id.in_(account_ids)))
        await session.execute(delete(AccountBan).where(AccountBan.account_id.in_(account_ids)))
        await session.execute(delete(AuditEntry).where(AuditEntry.actor_id.in_(account_ids)))
        await session.execute(delete(RefreshToken).where(RefreshToken.account_id.in_(account_ids)))
        await session.execute(
            delete(VerificationCode).where(VerificationCode.account_id.in_(account_ids))
        )
        await session.execute(
            delete(Chat).where(
                or_(Chat.customer_id.in_(account_ids), Chat.provider_id.in_(account_ids))
            )
        )
        await session.execute(delete(Account).where(Account.id.in_(account_ids)))
        await session.commit()
        result.accounts_removed = len(accounts)
        result.listings_removed = len(listing_ids)
        result.orders_removed = len(order_ids)
    return result


async def seed_demo_data(
    sessionmaker: async_sessionmaker[AsyncSession],
    password: str = DEFAULT_PASSWORD,
    reset: bool = False,
) -> SeedResult:
    """Create the demo accounts and listings, or wipe and recreate them with ``reset``."""
    result = SeedResult()
    if reset:
        removed = await reset_demo_data(sessionmaker)
        result.accounts_removed = removed.accounts_removed
        result.listings_removed = removed.listings_removed
        result.orders_removed = removed.orders_removed

    now = datetime.now(UTC)
    lifetime = timedelta(days=get_settings().listing_lifetime_days)
    accounts: dict[str, Account] = {}

    async with sessionmaker() as session:
        for spec in ACCOUNTS:
            account = await session.scalar(select(Account).where(Account.email == spec.email))
            if account is not None:
                if account.role != spec.role:
                    raise SeedError(
                        f"{spec.email} exists with role {account.role.value}, "
                        f"expected {spec.role.value}; remove the conflicting row first."
                    )
                result.accounts_existing += 1
            else:
                account = Account(
                    id=_account_id(spec.key),
                    display_name=spec.display_name,
                    public_slug=await next_profile_slug(session, spec.display_name),
                    email=spec.email,
                    phone=spec.phone,
                    password_hash=hash_password(password),
                    role=spec.role,
                    # Demo accounts stand in for users who already finished FR-004/FR-005.
                    email_verified=True,
                    phone_verified=True,
                )
                session.add(account)
                await session.flush()
                result.accounts_created += 1
            accounts[spec.key] = account
        await session.commit()
        result.accounts = [accounts[spec.key] for spec in ACCOUNTS]

        categories = await _demo_categories(session)
        for index, spec in enumerate(LISTINGS):
            listing_id = _listing_id(spec.key)
            if await session.get(Listing, listing_id) is not None:
                result.listings_existing += 1
                continue
            created_at = now - timedelta(hours=index * 3)
            paused_at = None
            if spec.expired:
                created_at = now - lifetime - timedelta(days=10)
                paused_at = created_at + lifetime - timedelta(days=3)
            expires_at = expiry_moment(expiry_date(created_at + lifetime))
            session.add(
                Listing(
                    id=listing_id,
                    owner_id=accounts[spec.owner].id,
                    type=spec.type,
                    category=spec.category,
                    title=spec.title,
                    description=spec.description,
                    price=Decimal(spec.price),
                    delivery_days=spec.delivery_days,
                    specs=[{"label": label, "value": value} for label, value in spec.specs],
                    preset=preset_copy(categories[spec.category]),
                    created_at=created_at,
                    paused_at=paused_at,
                    expires_at=expires_at,
                )
            )
            result.listings_created += 1
        await session.commit()

        commission = (await current_settings(session)).commission_percent
        for spec in ORDERS:
            order_id = _order_id(spec.key)
            existing = await session.get(Order, order_id)
            if existing:
                if (
                    spec.key == "review-report-demo"
                    and existing.details == LEGACY_REVIEW_ORDER_DETAILS
                ):
                    existing.details = ORDER_DETAILS[spec.key]
                result.orders_existing += 1
                if existing.chat_id is not None:
                    continue

            listing = await session.get(Listing, _listing_id(spec.listing))
            customer_id = accounts[spec.customer].id
            provider_id = accounts[spec.provider].id
            if existing and (existing.listing_id, existing.customer_id, existing.provider_id) != (
                listing.id,
                customer_id,
                provider_id,
            ):
                raise SeedError(f"Demo order {order_id} has different participants or listing.")

            chat = await session.scalar(
                select(Chat).where(
                    Chat.listing_id == listing.id,
                    Chat.customer_id == customer_id,
                    Chat.provider_id == provider_id,
                )
            )
            if chat is None:
                chat = Chat(
                    id=uuid.uuid5(
                        DEMO_NAMESPACE, f"chat:{spec.listing}:{spec.customer}:{spec.provider}"
                    ),
                    listing_id=listing.id,
                    customer_id=customer_id,
                    provider_id=provider_id,
                )
                session.add(chat)
                await session.flush()

            if existing:
                existing.chat_id = chat.id
                continue

            created_at = now - timedelta(days=1) if spec.status == OrderStatus.DONE else now
            session.add(
                Order(
                    id=order_id,
                    listing_id=listing.id,
                    chat_id=chat.id,
                    owner_id=listing.owner_id,
                    customer_id=customer_id,
                    provider_id=provider_id,
                    status=spec.status,
                    details=ORDER_DETAILS.get(spec.key, f"Demo order for “{listing.title}”."),
                    price=listing.price,
                    commission_percent=commission,
                    requirements=requirements_snapshot(listing),
                    created_at=created_at,
                    completed_at=now if spec.status == OrderStatus.DONE else None,
                )
            )
            result.orders_created += 1
        await session.flush()
        review_id = uuid.uuid5(DEMO_NAMESPACE, "review:report-review")
        if await session.get(ParticipantReview, review_id) is None:
            session.add(
                ParticipantReview(
                    id=review_id,
                    order_id=_order_id("review-report-demo"),
                    author_id=accounts["olena"].id,
                    target_id=accounts["digital-daily"].id,
                    rating=4,
                    text="Great collaboration on the banner placement.",
                )
            )
        await session.commit()

    return result


async def _demo_categories(session: AsyncSession) -> dict[str, AdCategory]:
    """The categories the demo listings use. Migration 0018 creates them; one an
    administrator deleted is added back (inactive ones stay inactive)."""
    categories = {item.slug: item for item in await session.scalars(select(AdCategory))}
    for slug in sorted({spec.category.value for spec in LISTINGS} - categories.keys()):
        category = default_category(slug)
        category.position = max((item.position for item in categories.values()), default=0) + 1
        session.add(category)
        categories[slug] = category
    await session.flush()
    return categories


def _print_summary(result: SeedResult, password: str) -> None:
    if result.accounts_removed or result.listings_removed or result.orders_removed:
        print(
            f"Removed {result.accounts_removed} demo accounts, "
            f"{result.listings_removed} demo listings, and {result.orders_removed} demo orders."
        )
    print(
        f"Accounts: {result.accounts_created} created, {result.accounts_existing} already present."
    )
    print(
        f"Listings: {result.listings_created} created, {result.listings_existing} already present."
    )
    print(f"Orders: {result.orders_created} created, {result.orders_existing} already present.")
    print(f"\nPassword for every demo account: {password}\n")
    print(f"{'ROLE':<13} {'EMAIL':<40} NAME")
    for account in result.accounts:
        print(f"{account.role.value:<13} {account.email:<40} {account.display_name}")
    print("\nSign in at http://localhost:5173/sign-in")
    print("\nParticipant review shortcuts:")
    print(
        "  Review order (customer and provider may each review): "
        f"/orders/{compact_uuid(_order_id('review-demo'))}"
    )
    print(
        f"  Order with a published review: /orders/{compact_uuid(_order_id('review-report-demo'))}"
    )


async def _run(args: argparse.Namespace) -> None:
    if not get_settings().allow_seed:
        raise SystemExit(
            "Refusing to seed: set ADIFY_ALLOW_SEED=true for this command. "
            "Use `just seed` for the local development database."
        )
    result = await seed_demo_data(get_sessionmaker(), password=args.password, reset=args.reset)
    _print_summary(result, args.password)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m adify_api.seed",
        description="Fill the development database with Adify demo accounts, listings, and orders.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="delete existing demo rows first, then recreate them",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("ADIFY_SEED_PASSWORD", DEFAULT_PASSWORD),
        help=f"password for every demo account (default: {DEFAULT_PASSWORD})",
    )
    _run_args = parser.parse_args()
    try:
        asyncio.run(_run(_run_args))
    except SeedError as error:
        raise SystemExit(f"Seed failed: {error}") from None


if __name__ == "__main__":
    main()
