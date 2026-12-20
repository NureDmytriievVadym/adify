"""Scheduled jobs, run once per invocation by cron: ``python -m adify_api.jobs``.

FR-048: cancel an order whose initial payment is overdue.
FR-049, FR-050: complete an order that sat in review for the full window; a disputed
order stays disputed.
FR-132: cancel a paid order whose provider did not start work in time, including one
waiting for an additional payment before work starts, and release its Mono funds.

FR-021: expire listings at 23:59 Kyiv time on the date their owner selected.
FR-022: expire the active listings of owners who have not signed in for three months.
FR-023: email those owners through the COM-003 channel (email is the interim choice).
ADY-066: send notification emails that failed again once their retry time has come.
ADY-060: remind dispute participants 24 hours before the counter-evidence period ends.

Use ``--job orders`` for all three order timeouts, or ``unpaid``, ``review``, and ``start``
for one of them. ``--job date`` runs at 23:59 Europe/Kyiv for owner-selected listing dates;
``--job inactivity`` runs the three-month rule and notices. ``--job listings`` runs both
listing rules without touching orders, and ``--job notifications`` retries failed
notification emails (run it every few minutes). ``--job report-notifications`` retries
pending report emails, ``--job dispute-reminders`` sends the 24-hour counter-evidence
reminders (run it hourly), and the default ``all`` runs every job.
``--now`` replays a later moment for demos and checks.
"""

import argparse
import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, datetime

from adify_api.core import registry as _models  # noqa: F401
from adify_api.core.db import get_sessionmaker
from adify_api.listings.expiry import (
    expire_due_listings,
    expire_inactive_listings,
    notify_inactive_owners,
)
from adify_api.moderation.report_notifications import retry_pending_emails
from adify_api.notifications.service import retry_due_emails
from adify_api.orders.disputes import send_evidence_reminders
from adify_api.orders.models import CancelReason
from adify_api.orders.workflow import (
    cancel_unpaid_orders,
    cancel_unstarted_orders,
    complete_reviewed_orders,
)
from adify_api.payments.mono import get_mono

logger = logging.getLogger(__name__)


@dataclass
class JobResult:
    # The total keeps older callers working; the two fields show which timeout fired.
    orders_canceled: int = 0
    orders_unpaid_canceled: int = 0
    orders_start_canceled: int = 0
    orders_completed: int = 0
    listings_expired_by_date: int = 0
    listings_expired_by_inactivity: int = 0
    notices_sent: int = 0
    report_emails_sent: int = 0
    emails_retried: int = 0
    dispute_reminders_sent: int = 0


async def run(now: datetime | None = None, job: str = "all") -> JobResult:
    """Run the selected jobs once and return their counts."""
    moment = now or datetime.now(UTC)
    result = JobResult()

    if job in ("all", "orders", "unpaid", "review", "start"):
        needs_mono = job in ("all", "orders", "unpaid", "start")
        mono = get_mono() if needs_mono else None
        if needs_mono and mono is None:
            logger.warning(
                "Mono is not configured; orders with funds at Mono will be retried next run."
            )
        async with get_sessionmaker()() as session:
            unpaid = (
                await cancel_unpaid_orders(session, mono, moment)
                if job in ("all", "orders", "unpaid")
                else []
            )
            unstarted = (
                await cancel_unstarted_orders(session, mono, moment)
                if job in ("all", "orders", "start")
                else []
            )
            completed = (
                await complete_reviewed_orders(session, moment)
                if job in ("all", "orders", "review")
                else []
            )
        for order in unpaid:
            print(f"Canceled order {order.id}: the initial payment was overdue.")
        for order in unstarted:
            why = (
                "no validated creative was attached in time"
                if order.cancel_reason == CancelReason.NO_VALIDATED_CREATIVE
                else "work did not start in time"
            )
            print(f"Canceled order {order.id}: {why}; funds released.")
        for order in completed:
            print(f"Completed order {order.id}: the review window ended.")
        result.orders_unpaid_canceled = len(unpaid)
        result.orders_start_canceled = len(unstarted)
        result.orders_canceled = len(unpaid) + len(unstarted)
        result.orders_completed = len(completed)

    if job in ("all", "listings", "date", "inactivity"):
        async with get_sessionmaker()() as session:
            due = (
                await expire_due_listings(session, moment)
                if job in ("all", "listings", "date")
                else []
            )
            inactive = (
                await expire_inactive_listings(session, moment)
                if job in ("all", "listings", "inactivity")
                else []
            )
            notices = (
                await notify_inactive_owners(session)
                if job in ("all", "listings", "inactivity")
                else 0
            )
        for listing in due:
            print(f"Expired by date: {listing.id} — {listing.title}")
        for listing in inactive:
            print(f"Expired by inactivity: {listing.id} — {listing.title}")
        result.listings_expired_by_date = len(due)
        result.listings_expired_by_inactivity = len(inactive)
        result.notices_sent = notices

    if job in ("all", "report-notifications"):
        async with get_sessionmaker()() as session:
            result.report_emails_sent = await retry_pending_emails(session)
    if job in ("all", "notifications"):
        async with get_sessionmaker()() as session:
            result.emails_retried = await retry_due_emails(session, moment)
    if job in ("all", "dispute-reminders"):
        async with get_sessionmaker()() as session:
            result.dispute_reminders_sent = await send_evidence_reminders(session, moment)

    print(
        "Jobs: "
        f"{result.orders_canceled} order(s) canceled "
        f"({result.orders_unpaid_canceled} unpaid, {result.orders_start_canceled} not started), "
        f"{result.orders_completed} completed after review, "
        f"{result.listings_expired_by_date} listing(s) expired by date, "
        f"{result.listings_expired_by_inactivity} by inactivity, "
        f"{result.notices_sent} expiry notice(s) sent, "
        f"{result.report_emails_sent} report email(s) sent, "
        f"{result.emails_retried} notification email(s) delivered on retry, "
        f"{result.dispute_reminders_sent} dispute evidence reminder(s) sent."
    )
    return result


def _moment(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="python -m adify_api.jobs",
        description="Run Adify's scheduled order and listing jobs once.",
    )
    parser.add_argument(
        "--now",
        type=_moment,
        help="pretend the job runs at this ISO date or time, e.g. 2026-11-14T23:59+02:00",
    )
    parser.add_argument(
        "--job",
        choices=(
            "all",
            "orders",
            "unpaid",
            "review",
            "start",
            "listings",
            "date",
            "inactivity",
            "notifications",
            "report-notifications",
            "dispute-reminders",
        ),
        default="all",
        help=(
            "all (default), every order timeout, the unpaid, review, or start timeout "
            "alone, both listing rules, owner-selected dates only, inactivity plus "
            "notices only, retry general notification emails or pending report emails, "
            "or send the 24-hour dispute evidence reminders"
        ),
    )
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    args = parser.parse_args()
    asyncio.run(run(args.now, args.job))


if __name__ == "__main__":
    main()
