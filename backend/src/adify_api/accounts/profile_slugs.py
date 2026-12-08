import re
import unicodedata
import uuid
from collections.abc import Container

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account


def profile_slug_base(display_name: str) -> str:
    normalized = unicodedata.normalize("NFKC", display_name).casefold()
    base = re.sub(r"[\W_]+", "-", normalized).strip("-")[:70].rstrip("-") or "profile"
    try:
        uuid.UUID(base)
    except ValueError:
        return base
    return f"profile-{base}"


def available_slug(base: str, occupied: Container[str]) -> str:
    if base not in occupied:
        return base
    number = 2
    while f"{base}-{number}" in occupied:
        number += 1
    return f"{base}-{number}"


async def next_profile_slug(session: AsyncSession, display_name: str) -> str:
    base = profile_slug_base(display_name)
    occupied = set(
        await session.scalars(
            select(Account.public_slug).where(Account.public_slug.startswith(base, autoescape=True))
        )
    )
    return available_slug(base, occupied)
