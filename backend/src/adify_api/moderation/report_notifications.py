import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, ForeignKey, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.accounts.models import Account
from adify_api.core.db import Base
from adify_api.core.mail import DeliveryError, send_email
from adify_api.moderation.models import ModerationReport, ReportStatus

logger = logging.getLogger(__name__)
FINAL_STATUSES = (ReportStatus.RESOLVED, ReportStatus.DISMISSED)


class ReportNotification(Base):
    __tablename__ = "report_notifications"

    report_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("moderation_reports.id", ondelete="CASCADE"), primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def notification_text(report: ModerationReport) -> tuple[str, str]:
    if report.status == ReportStatus.DISMISSED:
        return (
            "Your report was dismissed",
            f"We reviewed the {report.target_type} you reported and dismissed your report.\n\n"
            f"Dismissal reason: {report.dismissal_reason}",
        )
    message = (
        f"We reviewed the {report.target_type} you reported and marked your report as resolved."
    )
    if report.resolution_details:
        message += f"\n\nResolution details: {report.resolution_details}"
    return "Your report was resolved", message


async def list_for_reporter(session: AsyncSession, account_id: uuid.UUID, limit: int, offset: int):
    return await session.execute(
        select(ReportNotification, ModerationReport)
        .join(ModerationReport)
        .where(ModerationReport.author_id == account_id)
        .order_by(ReportNotification.created_at.desc(), ReportNotification.report_id.desc())
        .limit(limit)
        .offset(offset)
    )


async def unread_count(session: AsyncSession, account_id: uuid.UUID) -> int:
    return (
        await session.scalar(
            select(func.count())
            .select_from(ReportNotification)
            .join(ModerationReport)
            .where(ModerationReport.author_id == account_id, ReportNotification.read_at.is_(None))
        )
        or 0
    )


async def mark_read(session: AsyncSession, account_id: uuid.UUID, report_id: uuid.UUID) -> bool:
    updated = await session.scalar(
        update(ReportNotification)
        .where(
            ReportNotification.report_id == report_id,
            ReportNotification.report_id.in_(
                select(ModerationReport.id).where(ModerationReport.author_id == account_id)
            ),
        )
        .values(read_at=func.coalesce(ReportNotification.read_at, datetime.now(UTC)))
        .returning(ReportNotification.report_id)
    )
    if updated is None:
        return False
    await session.commit()
    return True


async def deliver_email(session: AsyncSession, report_id: uuid.UUID) -> bool:
    pending = (
        await session.execute(
            select(ReportNotification, ModerationReport, Account.email)
            .join(ModerationReport, ModerationReport.id == ReportNotification.report_id)
            .join(Account, Account.id == ModerationReport.author_id)
            .where(
                ReportNotification.report_id == report_id, ReportNotification.emailed_at.is_(None)
            )
            .with_for_update(of=ReportNotification, skip_locked=True)
        )
    ).one_or_none()
    if pending is None:
        return False
    notice, report, email = pending
    subject, message = notification_text(report)
    try:
        await send_email(email, subject, f"{message}\n\nReport ID: {report.id}")
    except DeliveryError:
        logger.warning("Could not email report notification %s. It remains pending.", report_id)
        await session.rollback()
        return False
    notice.emailed_at = datetime.now(UTC)
    await session.commit()
    return True


async def retry_pending_emails(session: AsyncSession, limit: int = 100) -> int:
    report_ids = list(
        await session.scalars(
            select(ReportNotification.report_id)
            .where(ReportNotification.emailed_at.is_(None))
            .order_by(ReportNotification.created_at, ReportNotification.report_id)
            .limit(limit)
        )
    )
    sent = 0
    for report_id in report_ids:
        sent += await deliver_email(session, report_id)
    return sent
