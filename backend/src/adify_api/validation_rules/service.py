"""FR-121, FR-122, FR-116: administrators manage the prohibited words and characters.

A change applies to the next check. Each one is audited with its old and new value:
``prohibited_word.added``/``.removed`` and ``prohibited_character.added``/``.removed``.
Listings already published are not re-checked; their text meets the current lists the next
time the owner saves it.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.validation_rules.checker import (
    ContentRules,
    Problem,
    check_creative,
    code_point,
    describe_character,
)
from adify_api.validation_rules.models import ProhibitedCharacter, ProhibitedWord

WORD_ADDED = "prohibited_word.added"
WORD_REMOVED = "prohibited_word.removed"
CHARACTER_ADDED = "prohibited_character.added"
CHARACTER_REMOVED = "prohibited_character.removed"


class RuleError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str, field: str | None = None) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg
        self.field = field


async def prohibited_words(session: AsyncSession) -> list[ProhibitedWord]:
    return list(await session.scalars(select(ProhibitedWord).order_by(ProhibitedWord.word)))


async def prohibited_characters(session: AsyncSession) -> list[ProhibitedCharacter]:
    return list(
        await session.scalars(select(ProhibitedCharacter).order_by(ProhibitedCharacter.code_point))
    )


async def load_rules(session: AsyncSession) -> ContentRules:
    """The lists in effect, ready for ``checker.find_prohibited`` and ``check_fields``."""
    words = await session.scalars(select(ProhibitedWord.word))
    codes = await session.scalars(select(ProhibitedCharacter.code_point))
    return ContentRules(words=tuple(words), characters=frozenset(chr(code) for code in codes))


async def check_creative_upload(
    session: AsyncSession, *, data: bytes, filename: str | None = None, text: str | None = None
) -> list[Problem]:
    """The ADY-055 entry point: ``checker.check_creative`` with the lists in effect.

    An empty list means the creative passed. Otherwise answer ``422`` with one
    ``{"loc": ["body", *problem.loc], "msg": problem.msg, "type": problem.type}`` per
    problem and do not store the file.
    """
    return check_creative(await load_rules(session), data=data, filename=filename, text=text)


async def _commit(session: AsyncSession, duplicate: RuleError) -> None:
    try:
        await session.commit()
    except IntegrityError:
        # Another administrator added the same entry a moment earlier.
        await session.rollback()
        raise duplicate from None


async def add_word(session: AsyncSession, actor: Account, word: str) -> ProhibitedWord:
    """Prohibit a normalized word or phrase (see ``checker.normalize_term``)."""
    duplicate = RuleError(409, "prohibited_word_exists", f"“{word}” is already prohibited.", "word")
    if await session.scalar(select(ProhibitedWord.id).where(ProhibitedWord.word == word)):
        raise duplicate
    now = datetime.now(UTC)
    entry = ProhibitedWord(word=word, created_at=now)
    session.add(entry)
    audit.record(
        session, actor, WORD_ADDED, "prohibited_word", word, {"old": None, "new": word}, at=now
    )
    await _commit(session, duplicate)
    return entry


async def remove_word(session: AsyncSession, actor: Account, word_id: uuid.UUID) -> None:
    entry = await session.get(ProhibitedWord, word_id)
    if entry is None:
        raise RuleError(404, "prohibited_word_not_found", "This word is not on the list.")
    await session.delete(entry)
    audit.record(
        session,
        actor,
        WORD_REMOVED,
        "prohibited_word",
        entry.word,
        {"old": entry.word, "new": None},
    )
    await session.commit()


async def add_character(
    session: AsyncSession, actor: Account, character: str
) -> ProhibitedCharacter:
    """Prohibit one character, already checked by ``checker.parse_character``."""
    duplicate = RuleError(
        409,
        "prohibited_character_exists",
        f"{describe_character(character)} is already prohibited.",
        "character",
    )
    number = ord(character)
    if await session.scalar(
        select(ProhibitedCharacter.id).where(ProhibitedCharacter.code_point == number)
    ):
        raise duplicate
    now = datetime.now(UTC)
    entry = ProhibitedCharacter(code_point=number, created_at=now)
    session.add(entry)
    audit.record(
        session,
        actor,
        CHARACTER_ADDED,
        "prohibited_character",
        code_point(character),
        {"old": None, "new": describe_character(character)},
        at=now,
    )
    await _commit(session, duplicate)
    return entry


async def remove_character(session: AsyncSession, actor: Account, character_id: uuid.UUID) -> None:
    entry = await session.get(ProhibitedCharacter, character_id)
    if entry is None:
        raise RuleError(404, "prohibited_character_not_found", "This character is not on the list.")
    await session.delete(entry)
    audit.record(
        session,
        actor,
        CHARACTER_REMOVED,
        "prohibited_character",
        code_point(entry.character),
        {"old": describe_character(entry.character), "new": None},
    )
    await session.commit()
