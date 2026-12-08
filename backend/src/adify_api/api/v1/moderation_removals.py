import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.auth.dependencies import Moderator
from adify_api.core.db import get_session
from adify_api.moderation import removals
from adify_api.moderation.schemas import ReportResponse

router = APIRouter(prefix="/moderation", tags=["Moderation"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


class ReviewRemovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_ids: list[uuid.UUID] = Field(min_length=1)


class ReviewRemovalResult(BaseModel):
    removed_ids: list[uuid.UUID]
    skipped_ids: list[uuid.UUID]


@router.delete("/listings/{listing_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_listing(listing_id: uuid.UUID, actor: Moderator, session: SessionDep) -> Response:
    if not await removals.remove_listing(session, actor.id, listing_id):
        raise HTTPException(status_code=404, detail="This listing could not be found.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/reviews/remove")
async def remove_reviews(
    data: ReviewRemovalRequest, actor: Moderator, session: SessionDep
) -> ReviewRemovalResult:
    review_ids = list(dict.fromkeys(data.review_ids))
    removed_ids = set(await removals.remove_reviews(session, actor.id, review_ids))
    return ReviewRemovalResult(
        removed_ids=[review_id for review_id in review_ids if review_id in removed_ids],
        skipped_ids=[review_id for review_id in review_ids if review_id not in removed_ids],
    )


@router.get("/listings/{listing_id}/reports")
async def listing_reports(
    listing_id: uuid.UUID,
    _actor: Moderator,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ReportResponse]:
    return [
        ReportResponse.model_validate(report)
        for report in await removals.listing_reports(session, listing_id, limit, offset)
    ]
