import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.auth.dependencies import ParticipantAccount
from adify_api.core.db import get_session
from adify_api.websites import service
from adify_api.websites.schemas import WebsiteCreate, WebsiteResponse

router = APIRouter(prefix="/accounts/me/websites", tags=["Websites"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def http_error(error: service.WebsiteError) -> HTTPException:
    detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
    return HTTPException(status_code=error.status_code, detail=detail)


@router.get("", response_model=list[WebsiteResponse])
async def list_websites(account: ParticipantAccount, session: SessionDep) -> list[WebsiteResponse]:
    """The signed-in user's connected websites and their verification status (FR-106)."""
    return [service.to_response(site) for site in await service.list_websites(session, account)]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=WebsiteResponse)
async def add_website(
    data: WebsiteCreate, account: ParticipantAccount, session: SessionDep
) -> WebsiteResponse:
    """Add a domain and issue the TXT token to publish on it (FR-106)."""
    try:
        website = await service.add_website(session, account, data.domain)
    except service.WebsiteError as error:
        raise http_error(error) from None
    return service.to_response(website)


@router.delete("/{website_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_website(
    website_id: uuid.UUID, account: ParticipantAccount, session: SessionDep
) -> None:
    """Remove a website, verified or not (FR-108). It no longer counts for publication checks."""
    try:
        website = await service.get_website(session, account, website_id)
        await service.remove_website(session, website)
    except service.WebsiteError as error:
        raise http_error(error) from None


@router.post("/{website_id}/token", response_model=WebsiteResponse)
async def reissue_token(
    website_id: uuid.UUID, account: ParticipantAccount, session: SessionDep
) -> WebsiteResponse:
    """Replace the TXT token of a website that is not verified yet, such as an expired one."""
    try:
        website = await service.get_website(session, account, website_id)
        website = await service.reissue_token(session, website)
    except service.WebsiteError as error:
        raise http_error(error) from None
    return service.to_response(website)


@router.post("/{website_id}/verify", response_model=WebsiteResponse)
async def verify_website(
    website_id: uuid.UUID, account: ParticipantAccount, session: SessionDep
) -> WebsiteResponse:
    """Check the domain's DNS for the TXT token; ``last_check_result`` says what was found."""
    try:
        website = await service.get_website(session, account, website_id)
        website = await service.verify_website(session, website)
    except service.WebsiteError as error:
        raise http_error(error) from None
    return service.to_response(website)
