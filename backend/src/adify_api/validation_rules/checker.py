"""FR-121, FR-122: find prohibited words and characters in text and in creatives.

Everything here is pure: ``service.load_rules`` reads the administrator's lists and callers
pass the result in. Listings check their text fields with ``check_fields``. Creative uploads
(ADY-055) call ``check_creative``, or ``service.check_creative_upload``, which loads the
rules first.

Matching rules
--------------

Characters
    A prohibited character matches its exact code point anywhere in the text. Nothing is
    normalized first, so an invisible U+200B ZERO WIDTH SPACE is found like any other.

Words and phrases
    Text and terms are compared after NFKC normalization (full-width and other compatibility
    forms become plain letters) and case folding, without invisible format characters such
    as U+200B or the soft hyphen. "CASINO", a full-width "casino", and "casino" with a soft
    hyphen inside therefore all match "casino". A term matches whole words only: letters
    and digits continue a word, anything else ends it. "casino" matches "online-casino",
    "#casino", and "casino_bonus", but not "casinos" or "casino2"; administrators add other
    forms as separate terms. The words of a phrase match across any run of spaces, hyphens,
    or underscores.
"""

import codecs
import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cached_property

from adify_api.core.storage import sniff_content_type

WORD_MAX_LENGTH = 60
WHITESPACE = re.compile(r"\s+")
# A letter or a digit: what continues a word. Underscores and punctuation end it.
ALNUM = r"[^\W_]"
PHRASE_GAP = r"[\s\-_]+"
CODE_POINT = re.compile(r"^U\+([0-9A-F]{4,6})$", re.IGNORECASE)
# Normal text needs these, so they can never be prohibited.
REQUIRED_CHARACTERS = frozenset(" \t\n\r")

Loc = tuple[str | int, ...]


@dataclass(frozen=True)
class Problem:
    """One reason a text or file is rejected.

    ``loc`` says where, relative to the request body, such as ``("title",)`` or
    ``("specs", 0, "value")``; the API puts it after ``"body"``. ``match`` is the
    prohibited word or character, or the offending value.
    """

    type: str
    msg: str
    match: str = ""
    loc: Loc = ()


def searchable(text: str) -> str:
    """Text as words are matched: NFKC, case-folded, without invisible format characters."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return unicodedata.normalize("NFKC", text.casefold())


def normalize_term(term: str) -> str:
    """A prohibited word or phrase as it is stored and shown: searchable, single-spaced."""
    return WHITESPACE.sub(" ", searchable(term)).strip()


def term_problem(term: str) -> tuple[str, str] | None:
    """Why a normalized term cannot be a prohibited word: (type, message), or ``None``."""
    if not term:
        return "prohibited_word_empty", "Enter a word or phrase."
    if len(term) > WORD_MAX_LENGTH:
        return "prohibited_word_too_long", f"Use at most {WORD_MAX_LENGTH} characters."
    if not any(ch.isalnum() for ch in term):
        return (
            "prohibited_word_without_letters",
            "Include a letter or digit. Add symbols to the prohibited characters instead.",
        )
    if any(unicodedata.category(ch) == "Cc" for ch in term):
        return "prohibited_word_control_character", "Remove the control characters."
    return None


def _term_pattern(term: str) -> re.Pattern[str]:
    body = PHRASE_GAP.join(re.escape(word) for word in term.split(" "))
    # Only a letter or digit at the edge of the term needs a word boundary there.
    before = f"(?<!{ALNUM})" if term[0].isalnum() else ""
    after = f"(?!{ALNUM})" if term[-1].isalnum() else ""
    return re.compile(f"{before}{body}{after}")


def is_visible(character: str) -> bool:
    """Whether the character shows on its own: not a control, format, space, or mark."""
    return unicodedata.category(character)[0] not in ("C", "Z", "M")


def code_point(character: str) -> str:
    return f"U+{ord(character):04X}"


def describe_character(character: str) -> str:
    """``U+200B ZERO WIDTH SPACE``, or ``“$” (U+0024 DOLLAR SIGN)`` for a visible one."""
    label = f"{code_point(character)} {unicodedata.name(character, '')}".strip()
    return f"“{character}” ({label})" if is_visible(character) else label


class CharacterError(ValueError):
    def __init__(self, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.type = type_
        self.msg = msg


def parse_character(value: str) -> str:
    """The character an administrator entered: the character itself, or its code point
    such as ``U+200B``, which is easier for invisible characters."""
    if len(value) != 1:
        match = CODE_POINT.match(value.strip())
        if match is None:
            raise CharacterError(
                "character_invalid", "Enter one character, or its code point such as U+200B."
            )
        number = int(match.group(1), 16)
        if number > 0x10FFFF:
            raise CharacterError("character_invalid", f"U+{number:04X} is not a character.")
        value = chr(number)
    category = unicodedata.category(value)
    if category == "Cs":
        raise CharacterError("character_invalid", f"{code_point(value)} is not a character.")
    if category[0] in ("L", "N"):
        raise CharacterError(
            "character_letter_or_digit",
            "Letters and digits cannot be prohibited characters. Add a prohibited word instead.",
        )
    if value in REQUIRED_CHARACTERS:
        raise CharacterError(
            "character_required",
            "Spaces, tabs, and line breaks are part of normal text and cannot be prohibited.",
        )
    return value


@dataclass(frozen=True)
class ContentRules:
    """The prohibited words (normalized) and characters in effect."""

    words: tuple[str, ...] = ()
    characters: frozenset[str] = frozenset()

    def __bool__(self) -> bool:
        return bool(self.words or self.characters)

    @cached_property
    def patterns(self) -> tuple[tuple[str, re.Pattern[str]], ...]:
        return tuple((word, _term_pattern(word)) for word in self.words)


def _what(problem_type: str, match: str) -> str:
    if problem_type == "prohibited_character":
        return f"the prohibited character {describe_character(match)}"
    noun = "phrase" if " " in match else "word"
    return f"the prohibited {noun} “{match}”"


def find_prohibited(
    text: str | None, rules: ContentRules, template: str = "Remove {what}."
) -> Problem | None:
    """The first prohibited character in ``text``, else the earliest prohibited word, or
    ``None`` when the text is acceptable. ``template`` words the message around ``{what}``,
    such as "the prohibited word “casino”"."""
    if not text or not rules:
        return None
    for character in text:
        if character in rules.characters:
            kind = "prohibited_character"
            return Problem(kind, template.format(what=_what(kind, character)), character)
    if not rules.words:
        return None
    prepared = searchable(text)
    found: tuple[int, str] | None = None
    for word, pattern in rules.patterns:
        match = pattern.search(prepared)
        if match and (found is None or match.start() < found[0]):
            found = (match.start(), word)
    if found is None:
        return None
    kind = "prohibited_word"
    return Problem(kind, template.format(what=_what(kind, found[1])), found[1])


def check_fields(fields: Iterable[tuple[Loc, str | None]], rules: ContentRules) -> list[Problem]:
    """At most one problem per field, each with the field's ``loc``; empty when all pass."""
    if not rules:
        return []
    problems = []
    for loc, text in fields:
        if problem := find_prohibited(text, rules):
            problems.append(replace(problem, loc=loc))
    return problems


def creative_text(data: bytes) -> str | None:
    """The text of a text-based creative (plain text, HTML, SVG, and so on), or ``None``.

    Images, videos, and PDFs are recognized by their signature and not read. Text is decoded
    as UTF-8, or as UTF-16 with a byte-order mark; anything else counts as binary. Reading
    text inside PDFs or images (OCR) is not supported.
    """
    if not data or sniff_content_type(data) is not None:
        return None
    try:
        if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            return data.decode("utf-16")
        if b"\x00" in data:
            return None
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def check_creative(
    rules: ContentRules,
    *,
    data: bytes,
    filename: str | None = None,
    text: str | None = None,
) -> list[Problem]:
    """FR-121/FR-122 for one creative upload; the hook for ADY-055.

    Checks the file name, the ad text sent with the creative (a caption or headline, when
    the upload has one), and the content of a text-based file. Every problem is returned,
    with ``loc`` ``("filename",)``, ``("text",)``, or ``("file",)``; an empty list means the
    creative passed. Format, file size, and pixel size are checked against the order's
    placement preset separately (``PlacementPreset.check_file``).
    """
    problems = check_fields([(("filename",), filename), (("text",), text)], rules)
    content = creative_text(data)
    if problem := find_prohibited(content, rules, "The file contains {what}."):
        problems.append(replace(problem, loc=("file",)))
    return problems
