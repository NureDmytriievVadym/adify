"""The six categories every installation starts with (FR-014).

Migration 0018 inserts a frozen copy of this data; the test database and the demo seed use
it directly. Administrators may rename, deactivate, delete, and add categories afterwards
(FR-114), so code must not assume that these are the only ones.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from adify_api.categories.models import AdCategory
from adify_api.categories.presets import PlacementPreset


class DefaultCategory(StrEnum):
    WEBSITE_BANNERS = "website-banners"
    SPONSORED_ARTICLES = "sponsored-articles"
    SOCIAL_MEDIA_POSTS = "social-media-posts"
    VIDEO_INTEGRATIONS = "video-integrations"
    STREAM_ADS = "stream-ads"
    IN_APP_MOBILE_ADS = "in-app-mobile-ads"


@dataclass(frozen=True)
class CategoryDefaults:
    slug: DefaultCategory
    name: str
    preset: dict[str, Any]


def _sizes(*sizes: tuple[int, int]) -> list[dict[str, int]]:
    return [{"width": width, "height": height} for width, height in sizes]


DEFAULTS: tuple[CategoryDefaults, ...] = (
    CategoryDefaults(
        DefaultCategory.WEBSITE_BANNERS,
        "Website banners",
        {
            "formats": ["JPG", "PNG", "GIF"],
            "dimensions": _sizes((728, 90), (300, 250), (160, 600), (320, 50)),
            "max_file_size_kb": 150,
        },
    ),
    CategoryDefaults(
        DefaultCategory.SPONSORED_ARTICLES,
        "Sponsored articles",
        {"formats": ["JPG", "PNG", "PDF", "TXT"], "max_file_size_kb": 5_120},
    ),
    CategoryDefaults(
        DefaultCategory.SOCIAL_MEDIA_POSTS,
        "Social media posts",
        {
            "formats": ["JPG", "PNG", "MP4"],
            "dimensions": _sizes((1080, 1080), (1080, 1350), (1080, 1920)),
            "max_file_size_kb": 30_720,
            "max_duration_seconds": 60,
        },
    ),
    CategoryDefaults(
        DefaultCategory.VIDEO_INTEGRATIONS,
        "Video integrations",
        {
            "formats": ["MP4"],
            "dimensions": _sizes((1920, 1080), (1080, 1920)),
            "max_file_size_kb": 51_200,
            "max_duration_seconds": 60,
        },
    ),
    CategoryDefaults(
        DefaultCategory.STREAM_ADS,
        "Stream ads",
        {
            "formats": ["PNG", "GIF", "MP4"],
            "dimensions": _sizes((1920, 1080)),
            "max_file_size_kb": 10_240,
            "max_duration_seconds": 30,
        },
    ),
    CategoryDefaults(
        DefaultCategory.IN_APP_MOBILE_ADS,
        "In-app mobile ads",
        {
            "formats": ["JPG", "PNG", "GIF"],
            "dimensions": _sizes((320, 50), (300, 250), (320, 480)),
            "max_file_size_kb": 150,
        },
    ),
)
DEFAULTS_BY_SLUG = {item.slug.value: item for item in DEFAULTS}


def default_category(slug: str) -> AdCategory:
    """A new row for one of the default categories, in its default place."""
    item = DEFAULTS_BY_SLUG[slug]
    return AdCategory(
        slug=item.slug.value,
        name=item.name,
        active=True,
        position=list(DEFAULTS_BY_SLUG).index(slug) + 1,
        preset=PlacementPreset.model_validate(item.preset).stored(),
    )


def default_categories() -> list[AdCategory]:
    return [default_category(item.slug.value) for item in DEFAULTS]
