"""FR-114, FR-115, FR-116: administrators manage the ad categories and their presets.

- Renaming changes the name everywhere at once; the slug that listings, filters, and order
  snapshots store never changes.
- A deactivated category is not offered for new listings or for moving a listing; listings
  that already use it keep it and stay in the marketplace. At least one category stays
  active.
- A category is deleted only while no listing uses it, whatever the listing's state:
  paused, expired, and soft-deleted listings keep their records (FR-020). Otherwise
  deactivating it is the way to retire it.
- A preset change applies to listings published afterwards (see ``presets``).

Every change is audited with its old and new value: ``category.created``, ``.renamed``,
``.activated``, ``.deactivated``, ``.deleted``, and ``placement_preset.changed``.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.categories.models import AdCategory
from adify_api.categories.presets import PlacementPreset
from adify_api.categories.schemas import CategoryCreate, CategoryUpdate, slug_problem
from adify_api.listings.models import Listing

TARGET = "ad_category"
CREATED = "category.created"
RENAMED = "category.renamed"
ACTIVATED = "category.activated"
DEACTIVATED = "category.deactivated"
DELETED = "category.deleted"
PRESET_CHANGED = "placement_preset.changed"


class CategoryError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str, field: str | None = None) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg
        self.field = field


@dataclass(frozen=True)
class Usage:
    """How many listings use a category: active ones, and all of them in any state."""

    active_listings: int = 0
    listings: int = 0


async def all_categories(session: AsyncSession) -> list[AdCategory]:
    """Every category, active or not, in display order."""
    return list(
        await session.scalars(select(AdCategory).order_by(AdCategory.position, AdCategory.name))
    )


async def get_category(session: AsyncSession, slug: str) -> AdCategory:
    category = await session.get(AdCategory, slug)
    if category is None:
        raise CategoryError(404, "category_not_found", "This category could not be found.")
    return category


async def usage(session: AsyncSession) -> dict[str, Usage]:
    now = datetime.now(UTC)
    is_active = and_(
        Listing.deleted_at.is_(None),
        Listing.expired_at.is_(None),
        Listing.paused_at.is_(None),
        Listing.expires_at > now,
    )
    rows = await session.execute(
        select(Listing.category, func.sum(case((is_active, 1), else_=0)), func.count()).group_by(
            Listing.category
        )
    )
    return {slug: Usage(int(active or 0), int(total)) for slug, active, total in rows}


async def offered_category(session: AsyncSession, slug: str) -> AdCategory:
    """The category a listing is being published in or moved to: it must exist and be
    active (FR-114). Raises ``CategoryError`` with ``field`` ``category`` otherwise."""
    category = await session.get(AdCategory, slug)
    if category is None:
        raise CategoryError(
            422, "category_unknown", "Choose one of the listed categories.", "category"
        )
    if not category.active:
        raise CategoryError(
            422,
            "category_inactive",
            f"{category.name} is no longer offered for new listings. Choose another category.",
            "category",
        )
    return category


def preset_copy(category: AdCategory) -> dict | None:
    """FR-115: what a listing published in ``category`` keeps; ``None`` without limits."""
    preset = PlacementPreset.from_stored(category.preset)
    return preset.stored() if preset else None


def slug_from_name(name: str) -> str:
    """``Podcast ads`` → ``podcast-ads``. Letters outside Latin are dropped, so a name
    such as ``Реклама в подкастах`` needs an explicit slug."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", ascii_name.lower()).strip("-")[:40].strip("-")


async def _ensure_name_free(session: AsyncSession, name: str, slug: str | None = None) -> None:
    taken = await session.scalar(
        select(AdCategory.slug).where(
            func.lower(AdCategory.name) == name.lower(), AdCategory.slug != (slug or "")
        )
    )
    if taken:
        raise CategoryError(
            409, "category_name_taken", f"Another category is already called {name}.", "name"
        )


async def _ensure_another_active(session: AsyncSession, category: AdCategory) -> None:
    others = await session.scalar(
        select(func.count())
        .select_from(AdCategory)
        .where(AdCategory.active.is_(True), AdCategory.slug != category.slug)
    )
    if not others:
        raise CategoryError(
            409,
            "last_active_category",
            "At least one category must stay active, or nobody could publish a listing.",
            "active",
        )


async def _commit(session: AsyncSession, conflict: CategoryError) -> None:
    try:
        await session.commit()
    except IntegrityError:
        # Another administrator took the name or slug, or a listing appeared, meanwhile.
        await session.rollback()
        raise conflict from None


async def create_category(
    session: AsyncSession, actor: Account, data: CategoryCreate
) -> AdCategory:
    slug = data.slug or slug_from_name(data.name)
    if problem := slug_problem(slug):
        raise CategoryError(
            422,
            "category_slug_required",
            f"This name cannot become a slug. {problem}",
            "slug",
        )
    taken = CategoryError(
        409, "category_slug_taken", f"A category with the slug {slug} already exists.", "slug"
    )
    if await session.get(AdCategory, slug) is not None:
        raise taken
    await _ensure_name_free(session, data.name)
    last = await session.scalar(select(func.max(AdCategory.position)))
    now = datetime.now(UTC)
    category = AdCategory(
        slug=slug,
        name=data.name,
        active=True,
        position=(last or 0) + 1,
        preset=data.preset.stored(),
        created_at=now,
        updated_at=now,
    )
    session.add(category)
    audit.record(
        session,
        actor,
        CREATED,
        TARGET,
        slug,
        {"old": None, "new": {"name": data.name, "preset": data.preset.stored()}},
        at=now,
    )
    await _commit(session, taken)
    return category


async def update_category(
    session: AsyncSession, actor: Account, category: AdCategory, data: CategoryUpdate
) -> AdCategory:
    """Apply the sent changes, all or nothing; an unchanged value is not audited."""
    sent = data.model_fields_set
    rename = "name" in sent and data.name is not None and data.name != category.name
    toggle = "active" in sent and data.active is not None and data.active != category.active
    old_preset = PlacementPreset.model_validate(category.preset or {})
    new_preset = data.preset if "preset" in sent else None
    change_preset = new_preset is not None and new_preset != old_preset

    if rename:
        await _ensure_name_free(session, data.name, category.slug)
    if toggle and not data.active:
        await _ensure_another_active(session, category)

    now = datetime.now(UTC)
    if rename:
        audit.record(
            session,
            actor,
            RENAMED,
            TARGET,
            category.slug,
            {"old": category.name, "new": data.name},
            at=now,
        )
        category.name = data.name
    if toggle:
        audit.record(
            session,
            actor,
            ACTIVATED if data.active else DEACTIVATED,
            TARGET,
            category.slug,
            {"old": category.active, "new": data.active},
            at=now,
        )
        category.active = data.active
    if change_preset:
        audit.record(
            session,
            actor,
            PRESET_CHANGED,
            TARGET,
            category.slug,
            {"old": old_preset.stored(), "new": new_preset.stored()},
            at=now,
        )
        category.preset = new_preset.stored()
    if rename or toggle or change_preset:
        category.updated_at = now
        await _commit(
            session,
            CategoryError(
                409,
                "category_name_taken",
                f"Another category is already called {data.name}.",
                "name",
            ),
        )
        await session.refresh(category)
    return category


async def delete_category(session: AsyncSession, actor: Account, category: AdCategory) -> None:
    used = (await usage(session)).get(category.slug, Usage())
    if used.listings:
        raise CategoryError(409, "category_in_use", _in_use_message(category, used))
    if category.active:
        await _ensure_another_active(session, category)
    old = {"name": category.name, "active": category.active, "preset": category.preset}
    await session.delete(category)
    audit.record(session, actor, DELETED, TARGET, category.slug, {"old": old, "new": None})
    await _commit(
        session,
        CategoryError(409, "category_in_use", f"{category.name} is in use. Deactivate it instead."),
    )


def _in_use_message(category: AdCategory, used: Usage) -> str:
    def count(number: int, noun: str) -> str:
        return f"{number} {noun}{'' if number == 1 else 's'}"

    if used.active_listings:
        where = count(used.active_listings, "active listing")
    else:
        verb = "is" if used.listings == 1 else "are"
        where = f"{count(used.listings, 'listing')} that {verb} paused, expired, or deleted"
    return f"{category.name} is used by {where}, so it cannot be deleted. Deactivate it instead."
