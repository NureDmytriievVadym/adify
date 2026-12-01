import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.auth.dependencies import VerifiedAccount
from adify_api.core.db import get_session
from adify_api.orders.service import OrderError, get_order
from adify_api.reviews import service
from adify_api.reviews.schemas import PublicReviewResponse, ReviewCreate, ReviewResponse

router = APIRouter(tags=["Reviews"])
SessionDep = Annotated[AsyncSession, Depends(get_session)]


def http_error(error: service.ReviewError) -> HTTPException:
    detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
    return HTTPException(status_code=error.status_code, detail=detail)


@router.post("/orders/{order_id}/reviews", response_model=ReviewResponse)
async def create_review(
    order_id: uuid.UUID,
    data: ReviewCreate,
    account: VerifiedAccount,
    session: SessionDep,
) -> ReviewResponse:
    try:
        order = await get_order(session, order_id, account)
        review = await service.create_review(session, order, account, data.rating, data.text)
    except OrderError as error:
        detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
        raise HTTPException(status_code=error.status_code, detail=detail) from None
    except service.ReviewError as error:
        raise http_error(error) from None
    return ReviewResponse.model_validate(review)


@router.get("/accounts/{account_id}/reviews", response_model=list[PublicReviewResponse])
async def public_reviews(account_id: uuid.UUID, session: SessionDep) -> list[PublicReviewResponse]:
    reviews = await service.public_reviews(session, account_id)
    if not reviews:
        return []
    author_rows = await session.execute(
        select(Account.id, Account.display_name, Account.public_slug).where(
            Account.id.in_({review.author_id for review in reviews})
        )
    )
    authors = {row.id: row for row in author_rows}
    return [
        PublicReviewResponse(
            **ReviewResponse.model_validate(review).model_dump(),
            author_display_name=authors[review.author_id].display_name,
            author_public_slug=authors[review.author_id].public_slug,
        )
        for review in reviews
    ]
