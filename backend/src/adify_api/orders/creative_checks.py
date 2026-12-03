"""FR-121–FR-123 (ADY-055): validate one creative against an order's requirements snapshot.

Everything here is pure. ``inspect`` returns the validation report, one entry per check with
the actual and the allowed value, plus what was measured. The file type comes from the first
bytes, never from the name. Images are measured with Pillow; MP4 duration, frame size and
codec are read from the container's own boxes.
"""

import io
import math
import re
import struct
import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from PIL import Image

from adify_api.categories.presets import CREATIVE_FORMATS, PlacementPreset
from adify_api.core import storage
from adify_api.validation_rules.checker import ContentRules, check_creative, creative_text

IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
FORMAT_NAMES = {content_type: name for name, content_type in CREATIVE_FORMATS.items()}
SOCIAL = "social-media-posts"
ARTICLE = "sponsored-articles"
# SRS Table 3. The placement presets do not carry text limits yet.
CAPTION_LIMIT = 2200
TEXT_LIMIT = 8000
HASHTAG_LIMIT = 30
ARTICLE_LINK_LIMIT = 3
H264 = frozenset({"avc1", "avc3"})
HASHTAG = re.compile(r"(?<!\w)#\w+")
LINK = re.compile(r"https?://", re.IGNORECASE)
# FR-122: zero-width and bidirectional-override characters.
INVISIBLE = frozenset(map(chr, [*range(0x200B, 0x200E), 0xFEFF]))
BIDI = frozenset(map(chr, [*range(0x202A, 0x202F), *range(0x2066, 0x206A)]))
EMOJI = re.compile("[\U0001f000-\U0001faff☀-➿️]")


@dataclass(frozen=True)
class Check:
    name: str
    label: str
    passed: bool
    actual: str
    allowed: str


@dataclass(frozen=True)
class Inspection:
    checks: list[Check]
    content_type: str | None = None
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)


@dataclass(frozen=True)
class Video:
    duration_seconds: float
    width: int
    height: int
    codec: str


def format_size(size: int) -> str:
    return f"{math.ceil(size / 1024):,} KB"


def _boxes(data: bytes) -> Iterator[tuple[str, bytes]]:
    offset = 0
    while offset + 8 <= len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        header = 8
        if size == 1 and offset + 16 <= len(data):
            size, header = struct.unpack_from(">Q", data, offset + 8)[0], 16
        elif size == 0:
            size = len(data) - offset
        if size < header or offset + size > len(data):
            return
        yield kind.decode("latin-1"), data[offset + header : offset + size]
        offset += size


def _child(data: bytes, *path: str) -> bytes | None:
    for name in path:
        found = next((body for kind, body in _boxes(data) if kind == name), None)
        if found is None:
            return None
        data = found
    return data


def read_mp4(data: bytes) -> Video | None:
    """Duration, frame size and codec of the first video track, or ``None`` if unreadable."""
    moov = _child(data, "moov")
    header = _child(moov or b"", "mvhd")
    if not moov or not header:
        return None
    try:
        if header[0] == 1:
            timescale, duration = struct.unpack_from(">IQ", header, 20)
        else:
            timescale, duration = struct.unpack_from(">II", header, 12)
        for kind, track in _boxes(moov):
            if kind != "trak":
                continue
            track_header = _child(track, "tkhd")
            description = _child(track, "mdia", "minf", "stbl", "stsd")
            if not track_header or not description:
                continue
            # The frame size closes the track header as two 16.16 fixed-point numbers.
            width, height = (value >> 16 for value in struct.unpack(">II", track_header[-8:]))
            if width and height and timescale:
                codec = description[12:16].decode("latin-1")
                return Video(duration / timescale, width, height, codec)
    except (struct.error, IndexError):
        return None
    return None


def read_image_size(data: bytes) -> tuple[int, int] | None:
    try:
        with Image.open(io.BytesIO(data)) as image:
            size = image.size
            image.verify()
    except Exception:  # Pillow raises many types for broken or oversized images.
        return None
    return size


def formatting_problem(text: str, emoji_allowed: bool) -> str | None:
    """FR-122: the first character or sequence that no creative text may contain."""
    text = text.replace("\r\n", "\n")
    previous, run = "", 0
    for character in text:
        code = f"U+{ord(character):04X}"
        if character != "\n" and unicodedata.category(character) == "Cc":
            return f"control character {code}"
        if character in INVISIBLE:
            return f"zero-width character {code}"
        if character in BIDI:
            return f"direction-override character {code}"
        run = run + 1 if character == previous else 1
        previous = character
        if run > 3 and unicodedata.category(character).startswith("P"):
            return f"more than three “{character}” in a row"
    if not emoji_allowed and EMOJI.search(text):
        return "emoji, which only social media captions allow"
    return None


def _dimension_check(width: int, height: int, preset: PlacementPreset | None) -> list[Check]:
    if preset is None or not preset.dimensions:
        return []
    allowed = ", ".join(f"{item.width}×{item.height}" for item in preset.dimensions)
    passed = any((item.width, item.height) == (width, height) for item in preset.dimensions)
    return [Check("dimensions", "Dimensions", passed, f"{width}×{height} px", f"{allowed} px")]


def _text_checks(text: str, category: str, caption: str) -> list[Check]:
    social = category == SOCIAL
    limit = CAPTION_LIMIT if social else TEXT_LIMIT
    checks = [
        Check(
            "text_length",
            "Text length",
            len(text) <= limit,
            f"{len(text):,} characters",
            f"≤ {limit:,} characters",
        )
    ]
    if social:
        count = len(HASHTAG.findall(caption))
        checks.append(
            Check(
                "hashtags",
                "Hashtags",
                count <= HASHTAG_LIMIT,
                str(count),
                f"≤ {HASHTAG_LIMIT}",
            )
        )
    if category == ARTICLE:
        count = len(LINK.findall(text))
        checks.append(
            Check(
                "links",
                "Links",
                count <= ARTICLE_LINK_LIMIT,
                str(count),
                f"≤ {ARTICLE_LINK_LIMIT}",
            )
        )
    return checks


def inspect(
    *,
    data: bytes | None,
    filename: str | None,
    text: str,
    category: str,
    preset: PlacementPreset | None,
    size_limit: int,
    rules: ContentRules,
) -> Inspection:
    """The validation report for a file, a text, or both.

    A file over ``size_limit`` may arrive truncated, so nothing but its size is reported.
    """
    checks: list[Check] = []
    content_type = None
    width = height = None
    duration = None
    formats = list(preset.formats) if preset and preset.formats else list(CREATIVE_FORMATS)
    allowed_formats = ", ".join(formats)

    if data is None:
        # Text alone is a creative only where a text file would be accepted.
        if "TXT" not in formats:
            checks.append(Check("file_type", "File type", False, "no file", allowed_formats))
    else:
        if len(data) > size_limit:
            actual = f"over {format_size(size_limit)}"
            return Inspection(
                [Check("file_size", "File size", False, actual, f"≤ {format_size(size_limit)}")]
            )
        content_type = storage.sniff_content_type(data) or (
            "text/plain" if creative_text(data) is not None else None
        )
        name = FORMAT_NAMES.get(content_type or "", "unrecognized")
        checks.append(
            Check("file_type", "File type", name in formats, name, allowed_formats),
        )
        checks.append(
            Check(
                "file_size",
                "File size",
                True,
                format_size(len(data)),
                f"≤ {format_size(size_limit)}",
            )
        )

    if data is not None and content_type in IMAGE_TYPES:
        if measured := read_image_size(data):
            width, height = measured
            checks += _dimension_check(width, height, preset)
        else:
            checks.append(Check("image", "Image", False, "cannot be read", "a complete image"))

    if data is not None and content_type == "video/mp4":
        if video := read_mp4(data):
            width, height, duration = video.width, video.height, video.duration_seconds
            checks.append(Check("codec", "Video codec", video.codec in H264, video.codec, "H.264"))
            checks += _dimension_check(width, height, preset)
            if preset and preset.max_duration_seconds:
                limit = preset.max_duration_seconds
                checks.append(
                    Check(
                        "duration",
                        "Duration",
                        duration <= limit,
                        f"{duration:g} s",
                        f"≤ {limit} s",
                    )
                )
        else:
            checks.append(Check("video", "Video", False, "cannot be read", "a complete MP4"))

    content = creative_text(data) if data is not None else None
    texts = [item for item in (text, content) if item]
    if texts:
        for item in texts:
            checks += _text_checks(item, category, text)
        problem = next(
            (
                found
                for found in (formatting_problem(item, category == SOCIAL) for item in texts)
                if found
            ),
            None,
        )
        checks.append(
            Check(
                "characters",
                "Characters",
                problem is None,
                problem or "no forbidden characters",
                "no control, invisible, or repeated characters",
            )
        )

    problems = check_creative(rules, data=data or b"", filename=filename, text=text or None)
    checks.append(
        Check(
            "content_rules",
            "Prohibited words and characters",
            not problems,
            " ".join(problem.msg for problem in problems) or "none found",
            "none",
        )
    )
    # A file and a text are measured separately; report each check once, a failure first.
    unique: dict[str, Check] = {}
    for check in checks:
        if check.name not in unique or (unique[check.name].passed and not check.passed):
            unique[check.name] = check
    return Inspection(list(unique.values()), content_type, width, height, duration)
