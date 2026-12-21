"""ADY-060 (FR-128, SW-008): the Android app registers its FCM token to receive pushes."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import CurrentAccount
from adify_api.core.db import get_session
from adify_api.notifications import push

router = APIRouter(prefix="/push-devices", tags=["Notifications"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]
ERRORS = {401: {"model": ErrorResponse, "description": "Not signed in"}}

Token = Annotated[str, Field(min_length=1, max_length=4096, pattern=r"^\S+$")]


class PushDeviceRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: Token
    platform: Literal["android"] = "android"


@router.put("", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORS)
async def register_push_device(
    data: PushDeviceRegistration, account: CurrentAccount, session: SessionDep
) -> Response:
    """Save this install's FCM registration token for the signed-in account.

    Call it after sign-in and whenever Firebase issues a new token. Registering a token
    that another account registered before moves it to you, so one phone gets the pushes
    of whoever is signed in on it.
    """
    await push.register_device(session, account.id, data.token, data.platform)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/{token}", status_code=status.HTTP_204_NO_CONTENT, responses=ERRORS)
async def unregister_push_device(
    token: Annotated[str, Path(min_length=1, max_length=4096)],
    account: CurrentAccount,
    session: SessionDep,
) -> Response:
    """Stop pushes to this install, before signing out. Deleting a token that is unknown
    or registered to another account changes nothing and still answers 204."""
    await push.unregister_device(session, account.id, token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
