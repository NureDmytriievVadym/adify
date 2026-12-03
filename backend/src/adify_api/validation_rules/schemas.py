import unicodedata
import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

from adify_api.validation_rules.checker import (
    CharacterError,
    Problem,
    code_point,
    is_visible,
    normalize_term,
    parse_character,
    term_problem,
)
from adify_api.validation_rules.models import ProhibitedCharacter, ProhibitedWord


class WordCreate(BaseModel):
    """A word or phrase; it is stored normalized: lower case, single spaces."""

    model_config = ConfigDict(extra="forbid")

    word: Annotated[str, Field(max_length=200)]

    @field_validator("word")
    @classmethod
    def usable_term(cls, value: str) -> str:
        term = normalize_term(value)
        if problem := term_problem(term):
            raise PydanticCustomError(*problem)
        return term


class CharacterCreate(BaseModel):
    """One character, pasted as itself or typed as its code point such as ``U+200B``."""

    model_config = ConfigDict(extra="forbid")

    character: Annotated[str, Field(min_length=1, max_length=20)]

    @field_validator("character")
    @classmethod
    def one_character(cls, value: str) -> str:
        try:
            return parse_character(value)
        except CharacterError as error:
            raise PydanticCustomError(error.type, error.msg) from None


class WordResponse(BaseModel):
    id: uuid.UUID
    word: str
    created_at: datetime

    @classmethod
    def from_model(cls, entry: ProhibitedWord) -> Self:
        return cls(id=entry.id, word=entry.word, created_at=entry.created_at)


class CharacterResponse(BaseModel):
    id: uuid.UUID
    # The character itself; invisible ones are best shown by ``code_point`` and ``name``.
    character: str
    code_point: str
    name: str
    visible: bool
    created_at: datetime

    @classmethod
    def from_model(cls, entry: ProhibitedCharacter) -> Self:
        character = entry.character
        return cls(
            id=entry.id,
            character=character,
            code_point=code_point(character),
            name=unicodedata.name(character, "").title() or "Control character",
            visible=is_visible(character),
            created_at=entry.created_at,
        )


class RulesResponse(BaseModel):
    """FR-121, FR-122: the lists in effect, words alphabetically, characters by code point."""

    words: list[WordResponse]
    characters: list[CharacterResponse]


class CheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Field(min_length=1, max_length=20_000)]


class ProblemResponse(BaseModel):
    loc: list[str | int]
    type: str
    msg: str
    match: str

    @classmethod
    def from_problem(cls, problem: Problem) -> Self:
        return cls(loc=list(problem.loc), type=problem.type, msg=problem.msg, match=problem.match)


class CheckResponse(BaseModel):
    """What a listing or creative check would answer for this sample; nothing is stored."""

    passed: bool
    problems: list[ProblemResponse]

    @classmethod
    def from_problems(cls, problems: list[Problem]) -> Self:
        return cls(
            passed=not problems, problems=[ProblemResponse.from_problem(p) for p in problems]
        )
