import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.listings.models import Listing
from adify_api.moderation.audit import ModerationAction
from adify_api.moderation.models import ModerationReport, ReportTarget
from adify_api.reviews.models import ParticipantReview


async def remove_listing(session: AsyncSession, actor_id: uuid.UUID, listing_id: uuid.UUID) -> bool:
    now = datetime.now(UTC)
    removed_id = await session.scalar(
        update(Listing)
        .where(Listing.id == listing_id, Listing.deleted_at.is_(None))
        .values(deleted_at=now, moderated_at=now)
        .returning(Listing.id)
    )
    if removed_id is None:
        return await session.scalar(select(Listing.id).where(Listing.id == listing_id)) is not None

    session.add(
        ModerationAction(
            actor_id=actor_id,
            action="remove_listing",
            target_type=ReportTarget.LISTING,
            target_id=listing_id,
            created_at=now,
        )
    )
    await session.commit()
    return True


async def remove_reviews(
    session: AsyncSession, actor_id: uuid.UUID, review_ids: list[uuid.UUID]
) -> list[uuid.UUID]:
    # Lock matching rows in a stable order for overlapping bulk removals.
    active_ids = list(
        await session.scalars(
            select(ParticipantReview.id)
            .where(ParticipantReview.id.in_(review_ids), ParticipantReview.deleted_at.is_(None))
            .order_by(ParticipantReview.id)
            .with_for_update()
        )
    )
    if not active_ids:
        return []

    now = datetime.now(UTC)
    removed_ids = list(
        await session.scalars(
            update(ParticipantReview)
            .where(ParticipantReview.id.in_(active_ids), ParticipantReview.deleted_at.is_(None))
            .values(deleted_at=now)
            .returning(ParticipantReview.id)
        )
    )
    session.add_all(
        ModerationAction(
            actor_id=actor_id,
            action="remove_review",
            target_type=ReportTarget.REVIEW,
            target_id=review_id,
            created_at=now,
        )
        for review_id in removed_ids
    )
    await session.commit()
    return removed_ids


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
