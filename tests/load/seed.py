"""Seed an empty, dedicated HTTPS integration database for one load campaign."""

import asyncio
import json
import os
import uuid
from decimal import Decimal

from adify_api.accounts.models import Account, AccountRole
from adify_api.categories.models import AdCategory
from adify_api.categories.service import preset_copy
from adify_api.chats.messages import ChatMessage
from adify_api.chats.models import Chat
from adify_api.core.db import get_sessionmaker
from adify_api.core.security import hash_password
from adify_api.listings.models import Listing, ListingType
from adify_api.orders.models import Order, OrderStatus
from adify_api.orders.service import requirements_snapshot
from adify_api.platform_settings.service import current_settings
from sqlalchemy import func, select


async def seed():
    if os.environ.get("ADIFY_LOAD_ISOLATED") != "yes":
        raise SystemExit("Use a dedicated synthetic load database.")
    pairs = int(os.environ.get("ADIFY_LOAD_PAIRS", "125"))
    listings = int(os.environ.get("ADIFY_LOAD_LISTINGS", "5000"))
    orders = int(os.environ.get("ADIFY_LOAD_ORDERS", "10000"))
    messages = int(os.environ.get("ADIFY_LOAD_MESSAGES", "5000"))
    if not 2 <= pairs <= 500 or listings < pairs or min(orders, messages) < 0:
        raise SystemExit("Invalid fixture counts.")

    password_hash = hash_password(os.environ["ADIFY_LOAD_PASSWORD"])
    async with get_sessionmaker()() as session:
        if await session.scalar(select(func.count()).select_from(Account)):
            raise SystemExit("Fixture seeding requires an empty account table.")
        categories = (await session.scalars(select(AdCategory).order_by(AdCategory.slug))).all()
        if not categories:
            raise SystemExit("Apply the existing migrations first.")
        commission = (await current_settings(session)).commission_percent
        fixtures = []
        for index in range(pairs):
            accounts = []
            for role, offset in ((AccountRole.PROVIDER, 0), (AccountRole.CUSTOMER, 1)):
                account = Account(
                    id=uuid.uuid4(),
                    display_name=f"Load {role.value} {index}",
                    public_slug=f"load-{role.value}-{index}",
                    email=f"load-{role.value}-{index}@example.com",
                    phone=f"+38000{index * 2 + offset:07d}",
                    password_hash=password_hash,
                    role=role,
                    email_verified=True,
                    phone_verified=True,
                )
                accounts.append(account)
            fixtures.append(tuple(accounts))
            session.add_all(accounts)
        await session.flush()

        catalog = []
        for index in range(listings):
            provider, _ = fixtures[index % pairs]
            category = categories[index % len(categories)]
            listing = Listing(
                id=uuid.uuid4(),
                owner_id=provider.id,
                type=ListingType.OFFER,
                category=category.slug,
                title=f"Synthetic placement {index}",
                description="Synthetic marketplace fixture",
                price=Decimal("100.00"),
                delivery_days=7,
                specs=[],
                preset=None if index < pairs else preset_copy(category),
            )
            catalog.append(listing)
        session.add_all(catalog)
        await session.flush()

        chats = []
        for index, (provider, customer) in enumerate(fixtures):
            chat = Chat(
                id=uuid.uuid4(),
                listing_id=catalog[index].id,
                provider_id=provider.id,
                customer_id=customer.id,
            )
            chats.append(chat)
        session.add_all(chats)
        await session.flush()

        for index in range(orders):
            pair = index % pairs
            provider, customer = fixtures[pair]
            listing = catalog[pair]
            session.add(
                Order(
                    listing_id=listing.id,
                    chat_id=chats[pair].id,
                    owner_id=provider.id,
                    provider_id=provider.id,
                    customer_id=customer.id,
                    status=OrderStatus.AWAITING_PAYMENT,
                    details="Synthetic historical order",
                    price=listing.price,
                    commission_percent=commission,
                    requirements=requirements_snapshot(listing),
                )
            )
        for index in range(messages):
            pair = index % pairs
            session.add(
                ChatMessage(
                    chat_id=chats[pair].id,
                    author_id=fixtures[pair][index % 2].id,
                    text=f"Synthetic historical message {index}",
                )
            )
        await session.commit()

    print(
        json.dumps(
            {
                "pairs": [
                    {
                        "provider": provider.email,
                        "customer": customer.email,
                        "chat": chats[index].id,
                        "listing": catalog[index].id,
                    }
                    for index, (provider, customer) in enumerate(fixtures)
                ],
                "listings": [listing.id for listing in catalog],
                "counts": {
                    "accounts": pairs * 2,
                    "listings": listings,
                    "orders": orders,
                    "messages": messages,
                    "chats": pairs,
                },
            },
            default=str,
        )
    )


if __name__ == "__main__":
    asyncio.run(seed())
