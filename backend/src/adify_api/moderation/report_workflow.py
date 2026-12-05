import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.moderation.models import ModerationReport, ReportStatus
from adify_api.moderation.report_notifications import FINAL_STATUSES, ReportNotification
from adify_api.moderation.schemas import ReportStatusChange

_ALLOWED_PREVIOUS = {
    ReportStatus.IN_REVIEW: ReportStatus.OPEN,
    ReportStatus.RESOLVED: ReportStatus.IN_REVIEW,
    ReportStatus.DISMISSED: ReportStatus.IN_REVIEW,
}


async def change_status(
    session: AsyncSession, report_id: uuid.UUID, change: ReportStatusChange
) -> bool:
    updated = await session.scalar(
        update(ModerationReport)
        .where(
            ModerationReport.id == report_id,
            ModerationReport.status == _ALLOWED_PREVIOUS[change.status],
        )
        .values(
            status=change.status,
            dismissal_reason=change.reason,
            resolution_details=change.resolution_details,
        )
        .returning(ModerationReport.id)
    )
    if updated is None:
        return False
    if change.status in FINAL_STATUSES:
        session.add(ReportNotification(report_id=updated))
    await session.commit()
    return True
