"""FR-115: placement presets, the limits a category's creatives must meet.

A preset lists the file formats, pixel sizes, file size, and duration a creative may have.
Administrators change it per category. A listing copies its category's preset when it is
published or moved to another category, and an order copies the listing's copy into its
requirements snapshot (FR-118). A change therefore applies to listings published afterwards;
existing listings and orders keep the preset they were created with. Creative validation
(ADY-055) checks uploads against the order's copy.
"""

from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

from adify_api.validation_rules.checker import Problem

# The formats a preset can allow, with the content type an upload must have. Every binary
# type is recognized from the file's first bytes (``core.storage.sniff_content_type``).
CREATIVE_FORMATS: dict[str, str] = {
    "JPG": "image/jpeg",
    "PNG": "image/png",
    "GIF": "image/gif",
    "WEBP": "image/webp",
    "MP4": "video/mp4",
    "PDF": "application/pdf",
    "TXT": "text/plain",
}
FORMAT_ALIASES = {"JPEG": "JPG"}
MAX_FILE_SIZE_KB = 512_000
MAX_DURATION_SECONDS = 3_600
PixelSize = Annotated[int, Field(ge=1, le=10_000)]


def _list_or(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])}, or {items[-1]}"


class Dimension(BaseModel):
    """An exact creative size in pixels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    width: PixelSize
    height: PixelSize


class PlacementPreset(BaseModel):
    """The limits of a category's creatives. An empty list or ``null`` means no limit.

    ``max_file_size_kb`` counts 1 KB as 1,024 bytes.
    """

    model_config = ConfigDict(extra="forbid")

    formats: Annotated[list[str], Field(max_length=20)] = []
    dimensions: Annotated[list[Dimension], Field(max_length=12)] = []
    max_file_size_kb: Annotated[int, Field(ge=1, le=MAX_FILE_SIZE_KB)] | None = None
    max_duration_seconds: Annotated[int, Field(ge=1, le=MAX_DURATION_SECONDS)] | None = None

    @field_validator("formats")
    @classmethod
    def known_formats(cls, formats: list[str]) -> list[str]:
        chosen = {name.strip().lstrip(".").upper() for name in formats}
        chosen = {FORMAT_ALIASES.get(name, name) for name in chosen}
        if unknown := sorted(chosen - CREATIVE_FORMATS.keys()):
            raise PydanticCustomError(
                "preset_format_unknown",
                "Choose formats from {allowed}; {unknown} is not one of them.",
                {"allowed": ", ".join(CREATIVE_FORMATS), "unknown": ", ".join(unknown)},
            )
        # Always in the same order, so an unchanged preset compares equal.
        return [name for name in CREATIVE_FORMATS if name in chosen]

    @field_validator("dimensions")
    @classmethod
    def distinct_dimensions(cls, dimensions: list[Dimension]) -> list[Dimension]:
        return list(dict.fromkeys(dimensions))

    @classmethod
    def from_stored(cls, value: dict[str, Any] | None) -> Self | None:
        """A stored copy, or ``None`` when there is none or it sets no limit."""
        if not value:
            return None
        preset = cls.model_validate(value)
        return None if preset.is_empty() else preset

    def is_empty(self) -> bool:
        return not (
            self.formats or self.dimensions or self.max_file_size_kb or self.max_duration_seconds
        )

    def stored(self) -> dict[str, Any]:
        return self.model_dump(mode="json")

    def check_file(self, content_type: str | None, size: int) -> list[Problem]:
        """FR-119 for ADY-055: a creative's format and file size against this preset.

        Pixel size and duration need the decoded file, so ADY-055 compares them with
        ``dimensions`` and ``max_duration_seconds`` itself.
        """
        problems = []
        allowed = {CREATIVE_FORMATS[name] for name in self.formats}
        if allowed and content_type not in allowed:
            problems.append(
                Problem(
                    "creative_format_not_allowed",
                    f"Upload a {_list_or(self.formats)} file.",
                    content_type or "",
                    ("file",),
                )
            )
        if self.max_file_size_kb is not None and size > self.max_file_size_kb * 1024:
            problems.append(
                Problem(
                    "creative_too_large",
                    f"The file is larger than {self.max_file_size_kb:,} KB.",
                    str(size),
                    ("file",),
                )
            )
        return problems
