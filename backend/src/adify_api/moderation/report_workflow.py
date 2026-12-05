import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.moderation.models import ModerationReport, ReportStatus
from adify_api.moderation.schemas import ReportStatusChange

REPORT_STATUS_CHANGED = "moderation.report_status_changed"

_ALLOWED_PREVIOUS = {
    ReportStatus.IN_REVIEW: (ReportStatus.OPEN,),
    ReportStatus.RESOLVED: (ReportStatus.IN_REVIEW,),
    ReportStatus.DISMISSED: (ReportStatus.OPEN, ReportStatus.IN_REVIEW),
}


async def change_status(
    session: AsyncSession, actor: Account, report_id: uuid.UUID, change: ReportStatusChange
) -> bool:
    """Move a report through its workflow and record the decision in the audit log."""
    report = await session.get(ModerationReport, report_id, with_for_update=True)
    if report is None or report.status not in _ALLOWED_PREVIOUS[change.status]:
        return False

    old = report.status
    report.status = change.status
    report.dismissal_reason = change.reason
    details = {"old": getattr(old, "value", old), "new": change.status.value}
    if change.reason is not None:
        details["reason"] = change.reason
    audit.record(
        session,
        actor,
        REPORT_STATUS_CHANGED,
        "moderation_report",
        str(report.id),
        details,
    )
    await session.commit()
    return True
