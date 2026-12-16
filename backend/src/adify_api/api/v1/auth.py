import logging
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.accounts.schemas import AccountResponse, ErrorResponse, FieldError
from adify_api.auth.schemas import (
    PasswordResetConfirmation,
    PasswordResetRequest,
    RefreshRequest,
    SignInRequest,
    TokenDelivery,
    TokenResponse,
)
from adify_api.auth.service import (
    AuthError,
    deliver_password_reset,
    request_password_reset,
    reset_password,
    rotate_refresh_token,
    sign_in,
    sign_out,
)
from adify_api.core.config import get_settings
from adify_api.core.db import get_session
from adify_api.core.mail import DeliveryError
from adify_api.core.security import create_access_token

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger(__name__)

REFRESH_COOKIE_PATH = "/api/v1/auth"
ERROR_STATUS = {
    "invalid_credentials": status.HTTP_401_UNAUTHORIZED,
    "invalid_refresh_token": status.HTTP_401_UNAUTHORIZED,
    "account_suspended": status.HTTP_403_FORBIDDEN,
    "account_banned": status.HTTP_403_FORBIDDEN,
    "reset_link_invalid": status.HTTP_400_BAD_REQUEST,
}
ERROR_RESPONSES = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not authenticated"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Suspended or banned"},
}

SessionDep = Annotated[AsyncSession, Depends(get_session)]


def _error(error: AuthError) -> JSONResponse:
    body = ErrorResponse(detail=[FieldError(loc=["body"], msg=error.msg, type=error.type)])
    return JSONResponse(status_code=ERROR_STATUS[error.type], content=body.model_dump())


def _tokens(account: Account, refresh_token: str, delivery: TokenDelivery) -> JSONResponse:
    settings = get_settings()
    body = TokenResponse(
        access_token=create_access_token(str(account.id), account.role),
        expires_in=settings.access_token_minutes * 60,
        refresh_token=refresh_token if delivery == "body" else None,
        account=AccountResponse.model_validate(account),
    )
    response = JSONResponse(content=body.model_dump(mode="json"))
    if delivery == "cookie":
        response.set_cookie(
            settings.refresh_cookie_name,
            refresh_token,
            max_age=settings.refresh_token_days * 24 * 60 * 60,
            path=REFRESH_COOKIE_PATH,
            secure=settings.refresh_cookie_secure,
            httponly=True,
            samesite="lax",
        )
    return response


@router.post("/sign-in", response_model=TokenResponse, responses=ERROR_RESPONSES)
async def sign_in_with_password(data: SignInRequest, session: SessionDep) -> JSONResponse:
    """FR-007: authenticate with email and password; MFA is out of scope for the MVP."""
    try:
        account, refresh_token = await sign_in(session, data.email, data.password)
    except AuthError as error:
        return _error(error)
    return _tokens(account, refresh_token, data.token_delivery)


@router.post("/refresh", response_model=TokenResponse, responses=ERROR_RESPONSES)
async def refresh(
    request: Request, session: SessionDep, data: RefreshRequest | None = None
) -> JSONResponse:
    """Exchange a refresh token for a new access token; the refresh token is rotated."""
    data = data or RefreshRequest()
    settings = get_settings()
    cookie = request.cookies.get(settings.refresh_cookie_name)
    try:
        account, refresh_token = await rotate_refresh_token(session, data.refresh_token or cookie)
    except AuthError as error:
        response = _error(error)
        response.delete_cookie(
            settings.refresh_cookie_name,
            path=REFRESH_COOKIE_PATH,
            secure=settings.refresh_cookie_secure,
            httponly=True,
        )
        return response
    return _tokens(account, refresh_token, data.token_delivery)


@router.post("/sign-out", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out_session(
    request: Request, session: SessionDep, data: RefreshRequest | None = None
) -> Response:
    """Revoke the refresh token; access tokens expire on their own within minutes."""
    settings = get_settings()
    cookie = request.cookies.get(settings.refresh_cookie_name)
    await sign_out(session, (data.refresh_token if data else None) or cookie)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(
        settings.refresh_cookie_name,
        path=REFRESH_COOKIE_PATH,
        secure=settings.refresh_cookie_secure,
        httponly=True,
    )
    return response


@router.post("/password-reset", status_code=status.HTTP_202_ACCEPTED)
async def request_reset_link(
    data: PasswordResetRequest, session: SessionDep, background: BackgroundTasks
) -> Response:
    """FR-081: email a single-use reset link to a verified address.

    Always 202, sent or not, so the answer never reveals whether an email is registered.
    """
    if issued := await request_password_reset(session, data.email):
        background.add_task(_deliver_reset_link, *issued)
    return Response(status_code=status.HTTP_202_ACCEPTED)


async def _deliver_reset_link(account: Account, token: str) -> None:
    # Delivered after the response, so a slow or failing SMTP server cannot be timed.
    try:
        await deliver_password_reset(account, token)
    except DeliveryError:
        logger.exception("Could not email the password reset link to account %s", account.id)


@router.post(
    "/password-reset/confirm",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        status.HTTP_400_BAD_REQUEST: {
            "model": ErrorResponse,
            "description": "Link expired, already used, or unknown",
        }
    },
)
async def confirm_reset(data: PasswordResetConfirmation, session: SessionDep) -> Response:
    """Set a new password; the link stops working and every session is signed out."""
    try:
        await reset_password(session, data.token, data.password)
    except AuthError as error:
        return _error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
