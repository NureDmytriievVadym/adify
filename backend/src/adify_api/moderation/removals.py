import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.listings.models import Listing
from adify_api.moderation.models import ModerationReport, ReportTarget
from adify_api.reviews.models import ParticipantReview

LISTING_REMOVED = "moderation.listing_removed"
REVIEW_REMOVED = "moderation.review_removed"


async def remove_listing(session: AsyncSession, actor: Account, listing_id: uuid.UUID) -> bool:
    """FR-070: hide a listing and keep the removal in the audit log.

    The listing row is retained so its orders, chats, and reports still resolve; only the
    audit entry records who removed it and when.
    """
    listing = await session.scalar(
        select(Listing).where(Listing.id == listing_id).with_for_update()
    )
    if listing is None:
        return False
    if listing.deleted_at is not None:
        return True

    now = datetime.now(UTC)
    listing.deleted_at = now
    listing.moderated_at = now
    audit.record(
        session,
        actor,
        LISTING_REMOVED,
        ReportTarget.LISTING,
        str(listing.id),
        {"old": "active", "new": "removed", "title": listing.title},
        at=now,
    )
    await session.commit()
    return True


async def remove_reviews(
    session: AsyncSession, actor: Account, review_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    """FR-070: hide reviews and keep one audit entry per removed review."""
    # Lock matching rows in a stable order for overlapping bulk removals.
    reviews = list(
        await session.scalars(
            select(ParticipantReview)
            .where(ParticipantReview.id.in_(review_ids), ParticipantReview.deleted_at.is_(None))
            .order_by(ParticipantReview.id)
            .with_for_update()
        )
    )
    if not reviews:
        return []

    now = datetime.now(UTC)
    for review in reviews:
        review.deleted_at = now
        audit.record(
            session,
            actor,
            REVIEW_REMOVED,
            ReportTarget.REVIEW,
            str(review.id),
            {
                "old": "published",
                "new": "removed",
                "rating": review.rating,
                "order_id": str(review.order_id),
            },
            at=now,
        )
    await session.commit()
    return [review.id for review in reviews]


async def listing_reports(
    session: AsyncSession, listing_id: uuid.UUID, limit: int, offset: int
) -> list[ModerationReport]:
    return list(
        await session.scalars(
            select(ModerationReport)
            .where(
                ModerationReport.target_type == ReportTarget.LISTING,
                ModerationReport.target_id == listing_id,
            )
            .order_by(ModerationReport.created_at.desc(), ModerationReport.id)
            .limit(limit)
            .offset(offset)
        )
    )
