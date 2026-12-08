import re
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator
from pydantic_core import PydanticCustomError

from adify_api.categories.models import AdCategory
from adify_api.categories.presets import PlacementPreset

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SLUG_MAX_LENGTH = 40
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60)]


def slug_problem(slug: str) -> str | None:
    """Why ``slug`` cannot identify a category, or ``None``."""
    if 2 <= len(slug) <= SLUG_MAX_LENGTH and SLUG.fullmatch(slug):
        return None
    return (
        f"Use 2 to {SLUG_MAX_LENGTH} lowercase Latin letters and digits, joined by single "
        "hyphens, such as podcast-ads."
    )


class CategoryResponse(BaseModel):
    """A category as every client sees it. Forms offer only active ones; listings keep
    showing the name of an inactive category they use."""

    slug: str
    name: str
    active: bool
    position: int
    # FR-115: what a listing published in this category now copies.
    preset: PlacementPreset

    @classmethod
    def from_model(cls, category: AdCategory, **extra: Any) -> Self:
        return cls(
            slug=category.slug,
            name=category.name,
            active=category.active,
            position=category.position,
            preset=PlacementPreset.model_validate(category.preset or {}),
            **extra,
        )


class AdminCategoryResponse(CategoryResponse):
    """With how many listings use the category: any use blocks deleting it."""

    active_listings: int
    listings: int


class CategoryCreate(BaseModel):
    """A new active category, placed last. The slug is derived from the name unless sent;
    it cannot change later."""

    model_config = ConfigDict(extra="forbid")

    name: Name
    slug: Annotated[str, StringConstraints(strip_whitespace=True)] | None = None
    preset: PlacementPreset = PlacementPreset()

    @field_validator("slug")
    @classmethod
    def usable_slug(cls, value: str | None) -> str | None:
        if value is not None and (problem := slug_problem(value)):
            raise PydanticCustomError("category_slug_invalid", problem)
        return value


class CategoryUpdate(BaseModel):
    """Only the fields sent change: rename, (de)activate, or replace the preset."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    active: bool | None = None
    preset: PlacementPreset | None = None

    @field_validator("*", mode="before")
    @classmethod
    def sent_values_are_set(cls, value: object) -> object:
        if value is None:
            raise PydanticCustomError("null_not_allowed", "This field cannot be empty.")
        return value
