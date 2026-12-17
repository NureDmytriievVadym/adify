import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.audit import service
from adify_api.audit.schemas import AuditEntryResponse, AuditPageResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.core.db import get_session

router = APIRouter(tags=["Audit log"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
}


@router.get("/admin/audit-log", response_model=AuditPageResponse, responses=ERRORS)
async def audit_log(
    _account: AdministratorAccount,
    session: SessionDep,
    action: Annotated[str | None, Query(min_length=1, max_length=60)] = None,
    actor_id: uuid.UUID | None = None,
    target_type: Annotated[str | None, Query(min_length=1, max_length=40)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AuditPageResponse:
    """FR-070, FR-103, FR-116: moderator and administrator actions, newest first.

    Moderators are refused too: only administrators can read the log, and the log is kept
    indefinitely.
    """
    page = await service.entries_page(
        session,
        action=action,
        actor_id=actor_id,
        target_type=target_type,
        limit=limit,
        offset=offset,
    )
    return AuditPageResponse(
        items=[AuditEntryResponse.from_entry(entry) for entry in page.items],
        total=page.total,
    )
