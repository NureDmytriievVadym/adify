from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import AccountRole
from adify_api.auth.dependencies import CurrentAccount
from adify_api.core.db import get_session
from adify_api.moderation import service
from adify_api.moderation.schemas import ReportCreate, ReportReceipt, ReportResponse

router = APIRouter(tags=["Moderation"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


@router.post("/reports", status_code=status.HTTP_201_CREATED)
async def report_target(
    data: ReportCreate, account: CurrentAccount, session: SessionDep
) -> ReportReceipt:
    try:
        report = await service.create_report(session, account.id, data)
    except service.OwnContentReport as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=[
                {
                    "loc": ["body", "target_id"],
                    "msg": f"You cannot report your own {error.target_type}.",
                    "type": f"own_{error.target_type}",
                }
            ],
        ) from None
    except service.ReportTargetNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=[
                {
                    "loc": ["body", "target_id"],
                    "msg": "The reported item could not be found.",
                    "type": "report_target_not_found",
                }
            ],
        ) from None
    return ReportReceipt.model_validate(report)


@router.get("/moderation/reports")
async def moderation_queue(
    account: CurrentAccount,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ReportResponse]:
    if account.role not in (AccountRole.MODERATOR, AccountRole.ADMINISTRATOR):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Moderation access required."
        )
    return [
        ReportResponse.model_validate(report)
        for report in await service.open_reports(session, limit, offset)
    ]
