import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.moderation.models import ModerationReport, ReportStatus
from adify_api.moderation.report_notifications import FINAL_STATUSES, ReportNotification
from adify_api.moderation.schemas import ReportStatusChange

REPORT_STATUS_CHANGED = "moderation.report_status_changed"

_ALLOWED_PREVIOUS = {
    ReportStatus.IN_REVIEW: ReportStatus.OPEN,
    ReportStatus.RESOLVED: ReportStatus.IN_REVIEW,
    ReportStatus.DISMISSED: ReportStatus.IN_REVIEW,
}


async def change_status(
    session: AsyncSession, actor: Account, report_id: uuid.UUID, change: ReportStatusChange
) -> bool:
    previous = _ALLOWED_PREVIOUS[change.status]
    updated = await session.scalar(
        update(ModerationReport)
        .where(
            ModerationReport.id == report_id,
            ModerationReport.status == previous,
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

    details = {"old": previous.value, "new": change.status.value}
    if change.reason is not None:
        details["reason"] = change.reason
    if change.resolution_details is not None:
        details["resolution_details"] = change.resolution_details
    audit.record(session, actor, REPORT_STATUS_CHANGED, "moderation_report", str(updated), details)

    if change.status in FINAL_STATUSES:
        session.add(ReportNotification(report_id=updated))
    await session.commit()
    return True
