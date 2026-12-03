from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.core.db import get_session
from adify_api.platform_settings import service
from adify_api.platform_settings.dependencies import CurrentSettings
from adify_api.platform_settings.schemas import (
    PlatformSettingsResponse,
    PublicSettingsResponse,
    SettingChangeResponse,
    SettingResponse,
    SettingsUpdate,
)

router = APIRouter(tags=["Platform settings"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
}


async def _settings_response(session: AsyncSession) -> PlatformSettingsResponse:
    stored = await service.stored_settings(session)
    current = await service.current_settings(session)
    return PlatformSettingsResponse(
        settings=[
            SettingResponse.build(spec, getattr(current, spec.key), stored.get(spec.key))
            for spec in service.SPECS
        ]
    )


@router.get("/admin/settings", response_model=PlatformSettingsResponse, responses=ERRORS)
async def read_settings(
    account: AdministratorAccount, session: SessionDep
) -> PlatformSettingsResponse:
    """FR-113: every platform setting with its value, default, allowed range, and unit."""
    return await _settings_response(session)


@router.patch(
    "/admin/settings",
    response_model=PlatformSettingsResponse,
    responses=ERRORS
    | {
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "model": ErrorResponse,
            "description": "A value is outside its allowed range; nothing was saved",
        }
    },
)
async def change_settings(
    data: SettingsUpdate, account: AdministratorAccount, session: SessionDep
) -> PlatformSettingsResponse:
    """FR-113, FR-116: change the settings sent; each change is audited with its old and new
    value. One unusable value saves nothing, and every unusable value is reported."""
    try:
        await service.update_settings(session, account, data.changes())
    except service.SettingsError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=[
                {"loc": ["body", key], "msg": message, "type": type_}
                for key, type_, message in error.errors
            ],
        ) from None
    return await _settings_response(session)


@router.get("/admin/settings/history", response_model=list[SettingChangeResponse], responses=ERRORS)
async def settings_history(
    account: AdministratorAccount,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[SettingChangeResponse]:
    """FR-116: the latest setting changes, newest first, with who made them."""
    entries = await service.setting_changes(session, limit)
    return [SettingChangeResponse.from_entry(entry) for entry in entries]


@router.get("/settings/public", response_model=PublicSettingsResponse)
async def public_settings(settings: CurrentSettings) -> PublicSettingsResponse:
    """The commission and upload limits in effect, for clients that check files before
    uploading them. No sign-in needed."""
    return PublicSettingsResponse.from_settings(settings)
