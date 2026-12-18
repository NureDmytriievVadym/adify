import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.auth.dependencies import ParticipantAccount
from adify_api.core.db import get_session
from adify_api.social import service
from adify_api.social.schemas import (
    ConnectionComplete,
    ConnectionCompleteResponse,
    ConnectionStart,
    ConnectionStartResponse,
    PlatformResponse,
    SocialAccountResponse,
)

router = APIRouter(prefix="/accounts/me/social-accounts", tags=["Social accounts"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def http_error(error: service.SocialError) -> HTTPException:
    detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
    return HTTPException(status_code=error.status_code, detail=detail)


@router.get("", response_model=list[SocialAccountResponse])
async def list_social_accounts(
    account: ParticipantAccount, session: SessionDep
) -> list[SocialAccountResponse]:
    """The external accounts whose ownership the signed-in user verified (FR-071, FR-073)."""
    return [service.to_response(item) for item in await service.list_accounts(session, account)]


@router.get("/platforms", response_model=list[PlatformResponse])
async def list_platforms(account: ParticipantAccount) -> list[PlatformResponse]:
    """Platforms that can be connected now; one without an integration is left out (SW-005)."""
    return service.list_platforms()


@router.post("/connect", response_model=ConnectionStartResponse)
async def start_connection(
    data: ConnectionStart, account: ParticipantAccount, session: SessionDep
) -> ConnectionStartResponse:
    """Start the platform's OAuth 2.0 authorization-code flow; open the returned URL."""
    try:
        url = await service.start_connection(session, account, data.platform, data.replace_id)
    except service.SocialError as error:
        raise http_error(error) from None
    return ConnectionStartResponse(authorize_url=url)


@router.post("/callback", response_model=ConnectionCompleteResponse)
async def complete_connection(
    data: ConnectionComplete, account: ParticipantAccount, session: SessionDep
) -> ConnectionCompleteResponse:
    """Finish the flow with what the platform sent back; no OAuth token is kept (FR-105)."""
    try:
        social, replaced = await service.complete_connection(
            session, account, data.state, data.code, data.error
        )
    except service.SocialError as error:
        raise http_error(error) from None
    return ConnectionCompleteResponse(account=service.to_response(social), replaced=replaced)


@router.delete("/{social_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect(
    social_id: uuid.UUID, account: ParticipantAccount, session: SessionDep
) -> Response:
    """Disconnect an external account (FR-074)."""
    try:
        social = await service.get_account(session, account, social_id)
    except service.SocialError as error:
        raise http_error(error) from None
    await service.disconnect(session, social)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
