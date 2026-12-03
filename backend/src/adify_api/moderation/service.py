import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountRole
from adify_api.chats.messages import ChatMessage
from adify_api.chats.models import Chat
from adify_api.listings.models import Listing
from adify_api.moderation.models import ModerationReport, ReportTarget
from adify_api.moderation.schemas import ReportCreate
from adify_api.reviews.models import ParticipantReview


class ReportTargetNotFound(Exception):
    pass


class OwnContentReport(Exception):
    def __init__(self, target_type: ReportTarget) -> None:
        super().__init__(target_type)
        self.target_type = target_type


async def _target_snapshot(
    session: AsyncSession, author_id: uuid.UUID, data: ReportCreate
) -> tuple[uuid.UUID, str | None]:
    match data.target_type:
        case ReportTarget.LISTING:
            listing = await session.get(Listing, data.target_id)
            if listing is not None and listing.moderated_at is None:
                if listing.owner_id == author_id:
                    raise OwnContentReport(data.target_type)
                return listing.owner_id, f"{listing.title}\n{listing.description}"
        case ReportTarget.MESSAGE:
            message = await session.scalar(
                select(ChatMessage)
                .join(Chat, Chat.id == ChatMessage.chat_id)
                .where(
                    ChatMessage.id == data.target_id,
                    or_(Chat.customer_id == author_id, Chat.provider_id == author_id),
                )
            )
            if message is not None:
                if message.author_id == author_id:
                    raise OwnContentReport(data.target_type)
                return message.author_id, message.text
        case ReportTarget.REVIEW:
            review = await session.get(ParticipantReview, data.target_id)
            if review is not None and review.deleted_at is None:
                if review.author_id == author_id:
                    raise OwnContentReport(data.target_type)
                return review.author_id, review.text
        case ReportTarget.ACCOUNT:
            account = await session.get(Account, data.target_id)
            if account is not None and account.role in (AccountRole.CUSTOMER, AccountRole.PROVIDER):
                if account.id == author_id:
                    raise OwnContentReport(data.target_type)
                return account.id, account.display_name
    raise ReportTargetNotFound


async def create_report(
    session: AsyncSession, author_id: uuid.UUID, data: ReportCreate
) -> ModerationReport:
    owner_id, target_text = await _target_snapshot(session, author_id, data)
    report = ModerationReport(
        author_id=author_id, target_owner_id=owner_id, target_text=target_text, **data.model_dump()
    )
    session.add(report)
    await session.commit()
    return report


async def open_reports(session: AsyncSession, limit: int, offset: int) -> list[ModerationReport]:
    return list(
        await session.scalars(
            select(ModerationReport)
            .where(ModerationReport.status == "open")
            .order_by(ModerationReport.created_at, ModerationReport.id)
            .limit(limit)
            .offset(offset)
        )
    )
