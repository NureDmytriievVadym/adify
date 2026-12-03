import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.orders.models import Order, OrderStatus
from adify_api.reviews.models import ParticipantReview


class ReviewError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


async def create_review(
    session: AsyncSession,
    order: Order,
    author: Account,
    rating: int,
    text: str,
) -> ParticipantReview:
    if order.status != OrderStatus.DONE:
        raise ReviewError(
            409, "order_not_done", "Reviews are allowed only after the order is done."
        )
    if author.id not in (order.customer_id, order.provider_id):
        raise ReviewError(
            403, "not_order_participant", "Only order participants can leave a review."
        )
    if not 1 <= rating <= 5:
        raise ReviewError(422, "invalid_rating", "Rating must be from 1 to 5 stars.")
    if len(text) > 500:
        raise ReviewError(422, "review_too_long", "Review text cannot exceed 500 characters.")
    target_id = order.provider_id if author.id == order.customer_id else order.customer_id

    review = ParticipantReview(
        order_id=order.id,
        author_id=author.id,
        target_id=target_id,
        rating=rating,
        text=text or None,
    )
    session.add(review)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise ReviewError(
            409, "review_already_exists", "You have already reviewed this order."
        ) from None
    await session.refresh(review)
    return review


async def public_reviews(session: AsyncSession, account_id: uuid.UUID) -> list[ParticipantReview]:
    return list(
        await session.scalars(
            select(ParticipantReview)
            .where(
                ParticipantReview.target_id == account_id, ParticipantReview.deleted_at.is_(None)
            )
            .order_by(ParticipantReview.created_at.desc())
        )
    )
