from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.core.db import get_session
from adify_api.platform_settings.service import PlatformSettings, current_settings


async def get_platform_settings(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PlatformSettings:
    """The platform settings in effect for this request."""
    return await current_settings(session)


CurrentSettings = Annotated[PlatformSettings, Depends(get_platform_settings)]
