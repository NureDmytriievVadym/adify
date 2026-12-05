import uuid

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from adify_api.accounts.models import Account
from adify_api.chats.messages import ChatMessage, list_messages
from adify_api.chats.models import Chat
from adify_api.listings.models import Listing
from adify_api.moderation.models import ModerationReport, ReportReason, ReportStatus, ReportTarget
from adify_api.moderation.schemas import (
    ReportedChat,
    ReportEntry,
    ReportPage,
    ReportPerson,
    ReportResponse,
)
from adify_api.reviews.models import ParticipantReview

reporter = aliased(Account)
reported_user = aliased(Account)
owner_id = func.coalesce(
    ModerationReport.target_owner_id,
    Listing.owner_id,
    ChatMessage.author_id,
    ParticipantReview.author_id,
    case((ModerationReport.target_type == ReportTarget.ACCOUNT, ModerationReport.target_id)),
)
removed = or_(
    and_(
        ModerationReport.target_type == ReportTarget.LISTING,
        or_(Listing.id.is_(None), Listing.deleted_at.is_not(None)),
    ),
    and_(ModerationReport.target_type == ReportTarget.MESSAGE, ChatMessage.id.is_(None)),
    and_(
        ModerationReport.target_type == ReportTarget.REVIEW,
        or_(ParticipantReview.id.is_(None), ParticipantReview.deleted_at.is_not(None)),
    ),
    and_(ModerationReport.target_type == ReportTarget.ACCOUNT, reported_user.id.is_(None)),
)


def _report_rows():
    return (
        select(
            ModerationReport,
            reporter,
            reported_user,
            owner_id,
            Listing.title,
            ParticipantReview.target_id,
            ParticipantReview.rating,
            removed,
        )
        .select_from(ModerationReport)
        .join(reporter, reporter.id == ModerationReport.author_id)
        .outerjoin(
            Listing,
            and_(
                ModerationReport.target_type == ReportTarget.LISTING,
                Listing.id == ModerationReport.target_id,
            ),
        )
        .outerjoin(
            ChatMessage,
            and_(
                ModerationReport.target_type == ReportTarget.MESSAGE,
                ChatMessage.id == ModerationReport.target_id,
            ),
        )
        .outerjoin(
            ParticipantReview,
            and_(
                ModerationReport.target_type == ReportTarget.REVIEW,
                ParticipantReview.id == ModerationReport.target_id,
            ),
        )
        .outerjoin(reported_user, reported_user.id == owner_id)
    )


def _entry(row) -> ReportEntry:
    report, author, owner, target_owner_id, listing_title, profile_id, rating, gone = row
    values = ReportResponse.model_validate(report).model_dump()
    title = None
    if report.target_type == ReportTarget.LISTING:
        title = listing_title or (report.target_text or "").partition("\n")[0]
    elif report.target_type == ReportTarget.ACCOUNT:
        title = owner.display_name if owner else report.target_text
    return ReportEntry(
        **values,
        reporter=ReportPerson.model_validate(author),
        reported_user=ReportPerson.model_validate(owner) if owner else None,
        reported_user_id=target_owner_id,
        target_title=title,
        review_profile_id=profile_id,
        review_rating=rating,
        target_removed=gone,
        dismissal_reason=report.dismissal_reason,
        resolution_details=report.resolution_details,
    )


async def report_page(
    session: AsyncSession,
    *,
    target_type: ReportTarget | None,
    target_id: uuid.UUID | None,
    status: ReportStatus | None,
    reason: ReportReason | None,
    limit: int,
    offset: int,
) -> ReportPage:
    query = _report_rows()
    if target_type is not None:
        query = query.where(ModerationReport.target_type == target_type)
    if target_id is not None:
        query = query.where(ModerationReport.target_id == target_id)
    if status is not None:
        query = query.where(ModerationReport.status == status)
    if reason is not None:
        query = query.where(ModerationReport.reason == reason)

    total = await session.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = await session.execute(
        query.order_by(ModerationReport.created_at.desc(), ModerationReport.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return ReportPage(
        items=[_entry(row) for row in rows],
        total=total or 0,
        statuses=list(ReportStatus),
    )


async def report_details(session: AsyncSession, report_id: uuid.UUID) -> ReportEntry | None:
    row = (
        await session.execute(_report_rows().where(ModerationReport.id == report_id))
    ).one_or_none()
    return _entry(row) if row else None


async def find_reported_chat(
    session: AsyncSession, report_id: uuid.UUID
) -> tuple[Chat, uuid.UUID] | None:
    row = (
        await session.execute(
            select(Chat, ChatMessage.id)
            .join(ChatMessage, ChatMessage.chat_id == Chat.id)
            .join(
                ModerationReport,
                and_(
                    ModerationReport.target_type == ReportTarget.MESSAGE,
                    ModerationReport.target_id == ChatMessage.id,
                ),
            )
            .where(
                ModerationReport.id == report_id,
                or_(
                    ModerationReport.author_id == Chat.customer_id,
                    ModerationReport.author_id == Chat.provider_id,
                ),
            )
        )
    ).one_or_none()
    return (row[0], row[1]) if row else None


async def reported_chat(session: AsyncSession, chat: Chat, message_id: uuid.UUID) -> ReportedChat:
    return ReportedChat(
        reported_message_id=message_id,
        participants=[
            ReportPerson.model_validate(chat.customer),
            ReportPerson.model_validate(chat.provider),
        ],
        messages=await list_messages(session, chat.id, viewer_id=None),
    )
