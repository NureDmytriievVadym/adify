import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.core.db import get_session
from adify_api.platform_settings.service import current_settings
from adify_api.validation_rules import service
from adify_api.validation_rules.checker import check_fields
from adify_api.validation_rules.schemas import (
    CharacterCreate,
    CharacterResponse,
    CheckRequest,
    CheckResponse,
    RulesResponse,
    WordCreate,
    WordResponse,
)
from adify_api.validation_rules.service import RuleError

router = APIRouter(prefix="/admin/validation", tags=["Validation rules"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
}
ADD_ERRORS = ERRORS | {
    status.HTTP_409_CONFLICT: {"model": ErrorResponse, "description": "Already on the list"}
}
REMOVE_ERRORS = ERRORS | {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not on the list"}
}


def _http_error(error: RuleError) -> HTTPException:
    loc = ["body", error.field] if error.field else ["body"]
    return HTTPException(
        status_code=error.status_code,
        detail=[{"loc": loc, "msg": error.msg, "type": error.type}],
    )


@router.get("", response_model=RulesResponse, responses=ERRORS)
async def read_rules(account: AdministratorAccount, session: SessionDep) -> RulesResponse:
    """FR-121, FR-122: the prohibited words and characters in effect."""
    return RulesResponse(
        words=[WordResponse.from_model(item) for item in await service.prohibited_words(session)],
        characters=[
            CharacterResponse.from_model(item)
            for item in await service.prohibited_characters(session)
        ],
    )


@router.post(
    "/words",
    status_code=status.HTTP_201_CREATED,
    response_model=WordResponse,
    responses=ADD_ERRORS,
)
async def add_word(
    data: WordCreate, account: AdministratorAccount, session: SessionDep
) -> WordResponse:
    """FR-121: prohibit a word or phrase in listings and creatives from now on.

    It is stored in lower case and matches whole words regardless of case; audited as
    ``prohibited_word.added``.
    """
    try:
        return WordResponse.from_model(await service.add_word(session, account, data.word))
    except RuleError as error:
        raise _http_error(error) from None


@router.delete("/words/{word_id}", status_code=status.HTTP_204_NO_CONTENT, responses=REMOVE_ERRORS)
async def remove_word(
    word_id: uuid.UUID, account: AdministratorAccount, session: SessionDep
) -> Response:
    """FR-121: allow the word again; audited as ``prohibited_word.removed``."""
    try:
        await service.remove_word(session, account, word_id)
    except RuleError as error:
        raise _http_error(error) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/characters",
    status_code=status.HTTP_201_CREATED,
    response_model=CharacterResponse,
    responses=ADD_ERRORS,
)
async def add_character(
    data: CharacterCreate, account: AdministratorAccount, session: SessionDep
) -> CharacterResponse:
    """FR-122: prohibit one character, sent as itself or as a code point such as ``U+200B``.

    Letters, digits, spaces, tabs, and line breaks cannot be prohibited. Audited as
    ``prohibited_character.added``.
    """
    try:
        return CharacterResponse.from_model(
            await service.add_character(session, account, data.character)
        )
    except RuleError as error:
        raise _http_error(error) from None


@router.delete(
    "/characters/{character_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=REMOVE_ERRORS,
)
async def remove_character(
    character_id: uuid.UUID, account: AdministratorAccount, session: SessionDep
) -> Response:
    """FR-122: allow the character again; audited as ``prohibited_character.removed``."""
    try:
        await service.remove_character(session, account, character_id)
    except RuleError as error:
        raise _http_error(error) from None
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/check", response_model=CheckResponse, responses=ERRORS)
async def check_text(
    data: CheckRequest, account: AdministratorAccount, session: SessionDep
) -> CheckResponse:
    """Try the lists on a sample text, as a listing field is checked. Nothing is stored."""
    problems = check_fields([(("text",), data.text)], await service.load_rules(session))
    return CheckResponse.from_problems(problems)


@router.post(
    "/check-file",
    response_model=CheckResponse,
    responses=ERRORS
    | {status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorResponse, "description": "Too large"}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def check_file(
    request: Request,
    account: AdministratorAccount,
    session: SessionDep,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> CheckResponse:
    """FR-121, FR-122: run the creative check that uploads use (ADY-055) on a sample file.

    The body is the raw file. The file name and the text of a text-based file (plain text,
    HTML, SVG) are checked; images, videos, and PDFs are recognized and their content is
    not read. Nothing is stored.
    """
    limit = (await current_settings(session)).max_attachment_bytes
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=[
                    {
                        "loc": ["body"],
                        "msg": f"A file can be at most {limit // (1024 * 1024)} MB.",
                        "type": "file_too_large",
                    }
                ],
            )
    problems = await service.check_creative_upload(session, data=bytes(data), filename=filename)
    return CheckResponse.from_problems(problems)
