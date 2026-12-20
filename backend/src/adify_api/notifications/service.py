"""COM-003: in-app and email notifications.

``notify`` records the notification first, so the recipient has it in the app even when
email delivery fails; the email outcome is stored on the same row. ADY-060 pushes the same
title and body to the recipient's Android devices (``notifications.push``). Stories that raise
events call the helpers below: opening a dispute calls ``notify_dispute_opened`` (FR-089,
ADY-031), and ADY-036 calls ``notify_report_outcome`` when a report is resolved or
dismissed (FR-102).
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.core.config import get_settings
from adify_api.core.mail import DeliveryError, send_email
from adify_api.notifications import push
from adify_api.notifications.models import EmailStatus, Notification, NotificationKind

logger = logging.getLogger(__name__)

PAGE_SIZE = 50
# ADY-066, the interim answer to the COM-003 retry TBD: wait longer after each failure and
# give up after the fifth attempt.
RETRY_DELAYS = (
    timedelta(minutes=5),
    timedelta(minutes=15),
    timedelta(hours=1),
    timedelta(hours=4),
)
MAX_EMAIL_ATTEMPTS = len(RETRY_DELAYS) + 1
# Deadlines in messages are on the calendar of the platform's users.
KYIV = ZoneInfo("Europe/Kyiv")


async def notify(
    session: AsyncSession,
    account: Account,
    kind: NotificationKind | str,
    title: str,
    body: str,
    link: str | None = None,
) -> Notification:
    """Record an in-app notification for ``account``, push it to their Android devices
    (ADY-060), and email a copy of it."""
    notification = Notification(
        account_id=account.id, kind=str(kind), title=title, body=body, link=link
    )
    session.add(notification)
    await session.commit()
    await push.push_to_account(session, account.id, push.PushMessage(str(kind), title, body, link))
    await send_notification_email(session, notification, account)
    return notification


def _email_text(notification: Notification, account: Account) -> str:
    link = (
        f"\n\nOpen it on Adify: {get_settings().web_base_url}{notification.link}"
        if notification.link
        else ""
    )
    return (
        f"Hello {account.display_name},\n\n{notification.body}{link}\n\n"
        "You can see all your notifications on the Notifications page of Adify.\n\n"
        "The Adify team\n"
    )


async def send_notification_email(
    session: AsyncSession, notification: Notification, account: Account
) -> bool:
    """Email one notification and record the outcome; a failure is logged, never raised."""
    notification.email_attempts += 1
    try:
        await send_email(
            account.email, f"Adify: {notification.title}", _email_text(notification, account)
        )
    except DeliveryError as error:
        logger.warning(
            "Could not email notification %s (attempt %s): %s",
            notification.id,
            notification.email_attempts,
            error,
        )
        notification.email_error = str(error)[:500]
        if notification.email_attempts >= MAX_EMAIL_ATTEMPTS:
            notification.email_status = EmailStatus.GIVEN_UP
            notification.next_email_at = None
        else:
            notification.email_status = EmailStatus.FAILED
            notification.next_email_at = (
                datetime.now(UTC) + RETRY_DELAYS[notification.email_attempts - 1]
            )
        await session.commit()
        return False
    notification.email_status = EmailStatus.SENT
    notification.emailed_at = datetime.now(UTC)
    notification.next_email_at = None
    notification.email_error = None
    await session.commit()
    return True


async def retry_due_emails(session: AsyncSession, now: datetime | None = None) -> int:
    """ADY-066: send every failed email whose retry time has come; returns how many arrived."""
    due = list(
        await session.scalars(
            select(Notification)
            .where(
                Notification.email_status == EmailStatus.FAILED,
                Notification.next_email_at <= (now or datetime.now(UTC)),
            )
            .order_by(Notification.next_email_at, Notification.id)
        )
    )
    sent = 0
    for notification in due:
        account = await session.get(Account, notification.account_id)
        if account and await send_notification_email(session, notification, account):
            sent += 1
    return sent


async def list_notifications(session: AsyncSession, account: Account) -> list[Notification]:
    return list(
        await session.scalars(
            select(Notification)
            .where(Notification.account_id == account.id)
            .order_by(Notification.created_at.desc(), Notification.id)
            .limit(PAGE_SIZE)
        )
    )


async def notify_listings_expired(
    session: AsyncSession, account: Account, listings: list[tuple[uuid.UUID, str]]
) -> Notification:
    """FR-023: one notice for every listing that expired because the owner was inactive."""
    lines = "\n".join(f"- {title}" for _, title in listings)
    single = len(listings) == 1
    return await notify(
        session,
        account,
        NotificationKind.LISTINGS_EXPIRED,
        "Your listing has expired" if single else f"{len(listings)} of your listings have expired",
        "Because the account had not been used for three months, "
        f"{'this listing has' if single else 'these listings have'} expired and "
        f"{'is' if single else 'are'} no longer shown in the marketplace:\n{lines}\n"
        "Publish a new listing when you are ready to advertise again.",
        f"/listings/{listings[0][0]}" if single else "/listings/mine",
    )


async def notify_dispute_opened(
    session: AsyncSession,
    *,
    order_id: uuid.UUID,
    order_title: str,
    opened_by: Account,
    other: Account,
    answer_by: datetime,
) -> Notification:
    """FR-089: the other participant learns about the dispute in the app and by email, with
    the end of their counter-evidence period (FR-090)."""
    due = answer_by.astimezone(KYIV)
    return await notify(
        session,
        other,
        NotificationKind.DISPUTE_OPENED,
        "A dispute was opened on your order",
        f"{opened_by.display_name} opened a dispute on the order “{order_title}”. "
        f"Add your counter-evidence on the order page by {due:%B} {due.day}, {due.year}, "
        f"{due:%H:%M} Kyiv time. A moderator decides only after that.",
        f"/orders/{order_id}",
    )


async def notify_report_outcome(
    session: AsyncSession,
    *,
    reporter: Account,
    outcome: Literal["resolved", "dismissed"],
    subject: str,
) -> Notification:
    """FR-102: the reporting user hears that their report was resolved or dismissed."""
    resolved = outcome == "resolved"
    return await notify(
        session,
        reporter,
        NotificationKind.REPORT_RESOLVED if resolved else NotificationKind.REPORT_DISMISSED,
        "Your report was resolved" if resolved else "Your report was dismissed",
        f"Thank you for reporting {subject}. "
        + (
            "A moderator reviewed it and took action."
            if resolved
            else "A moderator reviewed it and found no violation of the rules."
        ),
    )
