"""FR-052 (ADY-030): either participant disputes an order with a written explanation.

The FR-053 state machine (ADY-027) decides whether the order can be disputed: it must be in
progress, or in review before the automatic-completion deadline. Once disputed, only a
moderator can change it (FR-051).

ADY-031 (FR-089, FR-090): the other participant is notified in the app and by email, and has
a counter-evidence period of business days (a platform setting, 3 by default) to answer with
a note, files, or both. A moderator decides only after the period ends.

FR-054 (ADY-029, ADY-032): after the period a moderator decides with a written reason. A full
release pays the provider as for accepted work, a full refund returns every charge to the
customer's card, and a split returns part of the price and pays the provider for the rest;
each makes the order done. Asking for more evidence keeps the order disputed and starts a new
period in which both participants can add evidence.

ADY-060 (T3): ``send_evidence_reminders`` (``python -m adify_api.jobs --job
dispute-reminders``, hourly) reminds whoever can still add evidence 24 hours before the
period ends.
"""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.core import private_files
from adify_api.notifications import events
from adify_api.notifications.events import title_of, uah
from adify_api.notifications.models import NotificationKind
from adify_api.notifications.service import notify, notify_dispute_opened
from adify_api.orders.dispute_models import DisputeEvidenceRequest, OrderDispute
from adify_api.orders.errors import OrderError
from adify_api.orders.fees import provider_share, split_refund
from adify_api.orders.models import DisputeOutcome, Order, OrderEvidence, OrderStatus
from adify_api.orders.review import close_open_requests
from adify_api.orders.state_machine import OrderAction, check_transition
from adify_api.orders.work import NOTE_LIMIT as EVIDENCE_NOTE_LIMIT
from adify_api.orders.work import prepare_evidence_files, save_evidence_files
from adify_api.payments import refunds
from adify_api.payments.models import ACTIVE_REFUND_STATUSES, RefundReason
from adify_api.payments.mono import MonoClient, MonoError
from adify_api.payouts.service import KYIV, add_business_days, schedule_payout
from adify_api.platform_settings.service import current_settings

logger = logging.getLogger(__name__)

# The SRS sets no length; the same as an evidence note.
EXPLANATION_LIMIT = 2000
NOTE_LIMIT = 2000
# ADY-060 (T3): how long before the counter-evidence deadline the reminder goes out.
EVIDENCE_REMINDER_BEFORE = timedelta(hours=24)
# A period must have run this long before its reminder, so it never lands right after the
# notice that started the period.
EVIDENCE_REMINDER_MIN_AGE = timedelta(hours=12)


async def find_dispute(session: AsyncSession, order: Order) -> OrderDispute | None:
    return await session.scalar(select(OrderDispute).where(OrderDispute.order_id == order.id))


def evidence_deadline(opened_at: datetime, business_days: int) -> datetime:
    """FR-090: the same time of day, ``business_days`` Monday-to-Friday days after the dispute
    was opened, on the Kyiv calendar. Public holidays are not known, as for payouts."""
    local = opened_at.astimezone(KYIV)
    day = add_business_days(local.date(), business_days)
    return datetime.combine(day, local.time(), tzinfo=KYIV).astimezone(UTC)


def _aware(moment: datetime) -> datetime:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def kyiv_time(moment: datetime) -> str:
    local = _aware(moment).astimezone(KYIV)
    return f"{local:%B} {local.day}, {local.year}, {local:%H:%M} Kyiv time"


def evidence_period_open(dispute: OrderDispute, now: datetime | None = None) -> bool:
    """Whether the other participant can still add counter-evidence (FR-090)."""
    return (now or datetime.now(UTC)) < _aware(dispute.evidence_due_at)


def ensure_decidable(dispute: OrderDispute | None, now: datetime) -> None:
    """FR-090: a moderator decides a dispute only after its counter-evidence period."""
    if dispute is not None and evidence_period_open(dispute, now):
        raise OrderError(
            409,
            "counter_evidence_period_open",
            "The other participant can add counter-evidence until "
            f"{kyiv_time(dispute.evidence_due_at)}. Decide after that.",
        )


async def open_dispute(
    session: AsyncSession,
    order: Order,
    account: Account,
    explanation: str,
    files: list[tuple[str, bytes]],
) -> OrderDispute:
    """Move the order to disputed, keeping the explanation and any files."""
    settings = await current_settings(session)
    # Both participants may act at once; the row lock lets only one dispute through.
    await session.refresh(order, with_for_update=True)
    now = datetime.now(UTC)
    target = check_transition(order, OrderAction.DISPUTE, account, now=now, settings=settings)

    explanation = explanation.strip()
    if not explanation:
        raise OrderError(422, "dispute_explanation_required", "Explain what went wrong.")
    if len(explanation) > EXPLANATION_LIMIT:
        raise OrderError(
            422,
            "dispute_explanation_too_long",
            f"Keep the explanation within {EXPLANATION_LIMIT:,} characters.",
        )
    prepared = await prepare_evidence_files(files)

    evidence = None
    if prepared:
        evidence = OrderEvidence(
            order_id=order.id, author=account, note=None, files=prepared, created_at=now
        )
    dispute = OrderDispute(
        order_id=order.id,
        opened_by=account,
        explanation=explanation,
        evidence=evidence,
        created_at=now,
        evidence_due_at=evidence_deadline(now, settings.counter_evidence_business_days),
        # Set so the new dispute never loads them lazily outside the async session.
        counter_evidence=[],
        evidence_requests=[],
    )
    saved: list[tuple[uuid.UUID, str | None]] = []
    try:
        await save_evidence_files(prepared, files, saved)
        if evidence is not None:
            order.evidence.append(evidence)
        session.add(dispute)
        order.status = target
        await session.flush()
    except Exception:
        await session.rollback()
        await private_files.discard(saved)
        raise
    await session.commit()

    # FR-089: after the commit, so a mail outage never undoes the dispute (story #44).
    other_id = order.provider_id if account.id == order.customer_id else order.customer_id
    other = await session.get(Account, other_id)
    if other is not None:
        await notify_dispute_opened(
            session,
            order_id=order.id,
            order_title=title_of(order),
            opened_by=account,
            other=other,
            answer_by=dispute.evidence_due_at,
        )
    return dispute


async def add_counter_evidence(
    session: AsyncSession,
    order: Order,
    account: Account,
    note: str | None,
    files: list[tuple[str, bytes]],
) -> OrderDispute:
    """FR-090: the participant who did not open the dispute answers it with a note, files, or
    both, until the counter-evidence period ends. Each answer is also order evidence."""
    await session.refresh(order, with_for_update=True)
    dispute = await find_dispute(session, order)
    if dispute is None or order.status != OrderStatus.DISPUTED:
        raise OrderError(409, "order_not_disputed", "This order is not disputed.")
    # ADY-032: once a moderator asks for more evidence, both participants can add it.
    if account.id == dispute.opened_by_id and not dispute.evidence_requests:
        raise OrderError(
            403,
            "counter_evidence_not_yours",
            "You opened this dispute; the other participant answers it.",
        )
    now = datetime.now(UTC)
    if not evidence_period_open(dispute, now):
        raise OrderError(
            409,
            "counter_evidence_closed",
            f"Counter-evidence was accepted until {kyiv_time(dispute.evidence_due_at)}.",
        )
    clean_note = (note or "").strip() or None
    if clean_note and len(clean_note) > EVIDENCE_NOTE_LIMIT:
        raise OrderError(
            422,
            "evidence_note_too_long",
            f"Keep the note within {EVIDENCE_NOTE_LIMIT:,} characters.",
        )
    if not clean_note and not files:
        raise OrderError(422, "evidence_empty", "Add a note or at least one file.")
    prepared = await prepare_evidence_files(files)

    evidence = OrderEvidence(
        order_id=order.id, author=account, note=clean_note, files=prepared, created_at=now
    )
    saved: list[tuple[uuid.UUID, str | None]] = []
    try:
        await save_evidence_files(prepared, files, saved)
        order.evidence.append(evidence)
        dispute.counter_evidence.append(evidence)
        await session.flush()
    except Exception:
        await session.rollback()
        await private_files.discard(saved)
        raise
    await session.commit()
    return dispute


async def open_disputes(session: AsyncSession) -> list[tuple[OrderDispute, Order]]:
    """The moderators' queue: undecided disputes, the ones that can be decided first."""
    rows = await session.execute(
        select(OrderDispute, Order)
        .join(Order, Order.id == OrderDispute.order_id)
        .where(Order.status == OrderStatus.DISPUTED)
        .order_by(OrderDispute.evidence_due_at, OrderDispute.id)
    )
    return [(dispute, order) for dispute, order in rows]


async def staff_dispute(session: AsyncSession, order_id: uuid.UUID) -> tuple[OrderDispute, Order]:
    order = await staff_order(session, order_id)
    dispute = await find_dispute(session, order)
    if dispute is None:
        raise OrderError(404, "dispute_not_found", "This order has no dispute.")
    return dispute, order


async def staff_order(session: AsyncSession, order_id: uuid.UUID) -> Order:
    """A moderator reaches any order; participants use ``orders.service.get_order``."""
    order = await session.get(Order, order_id)
    if order is None:
        raise OrderError(404, "order_not_found", "This order could not be found.")
    return order


def _decision_note(note: str) -> str:
    """FR-054: every decision, and every request for more evidence, has a written reason."""
    note = note.strip()
    if not note:
        raise OrderError(422, "resolution_note_required", "Explain the decision.")
    if len(note) > NOTE_LIMIT:
        raise OrderError(
            422,
            "resolution_note_too_long",
            f"Keep the explanation within {NOTE_LIMIT:,} characters.",
        )
    return note


def _refund_for(order: Order, outcome: DisputeOutcome, provider_percent: int | None) -> Decimal:
    """What of the price the decision returns to the customer."""
    if outcome != DisputeOutcome.SPLIT:
        if provider_percent is not None:
            raise OrderError(
                422, "split_share_not_allowed", "Only a split gives the provider a share."
            )
        return order.price if outcome == DisputeOutcome.FULL_REFUND else Decimal("0.00")
    if provider_percent is None:
        raise OrderError(422, "split_share_required", "Choose the provider's share of the split.")
    if not 1 <= provider_percent <= 99:
        raise OrderError(
            422,
            "split_share_invalid",
            "The provider's share of a split is from 1% to 99%. "
            "For 0% or 100%, refund in full or release in full.",
        )
    return split_refund(order.price, provider_percent)


def _dispute_refunded(order: Order) -> Decimal:
    """What a decision on this dispute already returned, as an earlier attempt may have done
    before Mono failed."""
    return sum(
        (
            r.amount
            for r in order.refunds
            if r.reason == RefundReason.DISPUTE_REFUND and r.status in ACTIVE_REFUND_STATUSES
        ),
        start=Decimal("0.00"),
    )


def _payments_unavailable() -> OrderError:
    return OrderError(
        503, "payments_unavailable", "Payments are not available right now. Try again later."
    )


async def _return_everything(session: AsyncSession, order: Order, mono: MonoClient | None) -> None:
    """ADY-029: every charge refunded by its charged amount and any hold released."""
    outstanding = await refunds.money_to_return(session, order)
    if not outstanding and not order.refunds:
        raise OrderError(409, "nothing_to_refund", "Mono holds no money of this order.")
    if outstanding:
        if mono is None:
            raise _payments_unavailable()
        await refunds.return_funds(session, order, mono, RefundReason.DISPUTE_REFUND)


async def _return_part(
    session: AsyncSession, order: Order, mono: MonoClient | None, amount: Decimal
) -> None:
    """ADY-032: the customer's part of a split; a retry returns only what is still due."""
    already = _dispute_refunded(order)
    if already > amount:
        raise OrderError(
            409,
            "refund_already_made",
            f"{uah(already)} was already returned to the customer for this dispute. "
            "Give the customer at least that, or refund in full.",
        )
    due = amount - already
    if not due:
        return
    if mono is None:
        raise _payments_unavailable()
    if await refunds.refundable_total(session, order) < due:
        raise OrderError(409, "nothing_to_refund", "Mono holds less than that of this order.")
    await refunds.refund_part(session, order, mono, due, RefundReason.DISPUTE_REFUND)


async def resolve_dispute(
    session: AsyncSession,
    order: Order,
    moderator: Account,
    outcome: DisputeOutcome,
    note: str,
    mono: MonoClient | None,
    provider_percent: int | None = None,
) -> Order:
    """FR-054 (ADY-029, ADY-032): a moderator ends a dispute and the order becomes done.

    A full release pays the provider as for accepted work. A full refund returns every charge
    to the customer's card. A split returns the customer's part (the price less the
    provider's percent of it) and pays the provider for the rest. The platform fee is taken
    only from what the provider keeps.

    Money goes back through Mono before anything else changes: a Mono failure keeps the
    refunds Mono already accepted and leaves the order disputed, so the moderator can try
    again and only the rest is refunded.
    """
    await session.refresh(order, with_for_update=True)
    target = check_transition(order, OrderAction.RESOLVE_DISPUTE, moderator)
    dispute = await find_dispute(session, order)
    ensure_decidable(dispute, datetime.now(UTC))
    note = _decision_note(note)
    refund = _refund_for(order, outcome, provider_percent)
    if outcome == DisputeOutcome.FULL_RELEASE and _dispute_refunded(order):
        raise OrderError(
            409,
            "refund_already_made",
            f"{uah(_dispute_refunded(order))} was already returned to the customer for this "
            "dispute. Refund in full or split instead.",
        )
    try:
        if outcome == DisputeOutcome.FULL_REFUND:
            await _return_everything(session, order, mono)
        elif outcome == DisputeOutcome.SPLIT:
            await _return_part(session, order, mono, refund)
    except MonoError as error:
        await session.commit()  # keep what Mono already did; the order stays disputed
        logger.error("Refunding disputed order %s failed: %s", order.id, error)
        raise OrderError(
            502, "payment_provider_error", "Mono could not refund the payment. Try again."
        ) from None

    now = datetime.now(UTC)
    if dispute is not None:
        dispute.resolved_at = now
        dispute.resolved_by = moderator
        dispute.resolution_note = note
    order.dispute_outcome = outcome
    order.dispute_refund_amount = refund
    # Like accepted work: the requests nobody can answer any more are closed (ADY-023/024/064).
    close_open_requests(order, now)
    order.status = target
    order.completed_at = now
    share = provider_share(order)
    if share > 0:
        # FR-057 (ADY-028): the provider is paid for their share as for accepted work.
        schedule_payout(order, now)
    audit.record(
        session,
        moderator,
        "dispute.resolved",
        "order",
        str(order.id),
        {
            "outcome": outcome.value,
            "refunded": str(_dispute_refunded(order)),
            "provider_share": str(share),
            "note": note,
        },
        at=now,
    )
    await session.commit()
    await _tell_participants(
        session,
        order,
        NotificationKind.DISPUTE_RESOLVED,
        "A moderator decided the dispute",
        f"A moderator decided the dispute on “{title_of(order)}”: "
        f"{_outcome_text(order, outcome, refund, share)}\nReason: {note}",
    )
    return order


def _outcome_text(order: Order, outcome: DisputeOutcome, refund: Decimal, share: Decimal) -> str:
    if outcome == DisputeOutcome.FULL_RELEASE:
        return f"the provider keeps the full price of {uah(order.price)}. The order is done."
    if outcome == DisputeOutcome.FULL_REFUND:
        return (
            f"the customer gets the full price of {uah(order.price)} back to the card they "
            "paid with. The order is done."
        )
    return (
        f"the customer gets {uah(refund)} back to the card they paid with, and the provider "
        f"keeps {uah(share)}. The order is done."
    )


async def request_more_evidence(
    session: AsyncSession, order: Order, moderator: Account, note: str
) -> OrderDispute:
    """FR-054 (ADY-032): the moderator needs more to decide. The order stays disputed, a new
    counter-evidence period of business days starts (the platform setting, as when the
    dispute opened), and both participants can add evidence until it ends."""
    settings = await current_settings(session)
    await session.refresh(order, with_for_update=True)
    check_transition(order, OrderAction.REQUEST_EVIDENCE, moderator)
    dispute = await find_dispute(session, order)
    if dispute is None:
        raise OrderError(404, "dispute_not_found", "This order has no dispute.")
    now = datetime.now(UTC)
    ensure_decidable(dispute, now)
    note = _decision_note(note)
    due = evidence_deadline(now, settings.counter_evidence_business_days)
    dispute.evidence_due_at = due
    # ADY-060: the new period gets its own 24-hour reminder.
    dispute.evidence_reminder_for = None
    dispute.evidence_requests.append(
        DisputeEvidenceRequest(requested_by_id=moderator.id, note=note, created_at=now, due_at=due)
    )
    audit.record(
        session,
        moderator,
        "dispute.evidence_requested",
        "order",
        str(order.id),
        {"note": note, "due_at": due.isoformat()},
        at=now,
    )
    await session.commit()
    await _tell_participants(
        session,
        order,
        NotificationKind.DISPUTE_EVIDENCE_REQUESTED,
        "A moderator asked for more evidence",
        f"A moderator needs more evidence to decide the dispute on “{title_of(order)}”:\n"
        f"{note}\nAdd it on the order page by {kyiv_time(due)}. "
        "The moderator decides after that.",
    )
    return dispute


def can_add_evidence(dispute: OrderDispute, order: Order) -> list[uuid.UUID]:
    """Who may still add evidence while the period runs (FR-090, ADY-032): the participant
    who did not open the dispute, and both once a moderator asked for more evidence."""
    participants = [order.customer_id, order.provider_id]
    if dispute.evidence_requests:
        return participants
    return [account_id for account_id in participants if account_id != dispute.opened_by_id]


def evidence_period_start(dispute: OrderDispute) -> datetime:
    """When the current counter-evidence period began: the latest request for more evidence
    (ADY-032), or the opening of the dispute."""
    if dispute.evidence_requests:
        return _aware(dispute.evidence_requests[-1].created_at)
    return _aware(dispute.created_at)


def reminder_worthwhile(dispute: OrderDispute, now: datetime) -> bool:
    """A reminder right after the "dispute opened" or "more evidence" notice only repeats it:
    skip periods no longer than the reminder window, and periods that began less than
    ``EVIDENCE_REMINDER_MIN_AGE`` ago (a later run reminds those)."""
    start = evidence_period_start(dispute)
    if _aware(dispute.evidence_due_at) - start <= EVIDENCE_REMINDER_BEFORE:
        return False
    return now - start >= EVIDENCE_REMINDER_MIN_AGE


async def claim_reminder(session: AsyncSession, dispute_id: uuid.UUID, due: datetime) -> bool:
    """Mark the reminder for ``due`` as sent unless another run already did; the
    conditional UPDATE is atomic, so overlapping job runs never both remind."""
    claimed = await session.execute(
        update(OrderDispute)
        .where(
            OrderDispute.id == dispute_id,
            OrderDispute.evidence_due_at == due,
            or_(
                OrderDispute.evidence_reminder_for.is_(None),
                OrderDispute.evidence_reminder_for != due,
            ),
        )
        .values(evidence_reminder_for=due)
        .execution_options(synchronize_session=False)
    )
    await session.commit()
    return claimed.rowcount == 1


async def send_evidence_reminders(session: AsyncSession, now: datetime | None = None) -> int:
    """ADY-060 (T3): remind whoever can still add evidence that the counter-evidence period
    ends within 24 hours, once per deadline; returns how many reminders were sent.

    Run hourly. A deadline already past or more than 24 hours away is skipped, and a new
    deadline from ``request_more_evidence`` is reminded again. A period of 24 hours or
    less, or one that began less than 12 hours ago, gets no reminder yet (see
    ``reminder_worthwhile``).
    """
    moment = (now or datetime.now(UTC)).astimezone(UTC)
    rows = await session.execute(
        select(OrderDispute, Order)
        .join(Order, Order.id == OrderDispute.order_id)
        .where(
            Order.status == OrderStatus.DISPUTED,
            OrderDispute.resolved_at.is_(None),
            OrderDispute.evidence_due_at > moment,
            OrderDispute.evidence_due_at <= moment + EVIDENCE_REMINDER_BEFORE,
            or_(
                OrderDispute.evidence_reminder_for.is_(None),
                OrderDispute.evidence_reminder_for != OrderDispute.evidence_due_at,
            ),
        )
        .order_by(OrderDispute.evidence_due_at, OrderDispute.id)
    )
    candidates = [
        (dispute, order, dispute.evidence_due_at, can_add_evidence(dispute, order))
        for dispute, order in rows
        if reminder_worthwhile(dispute, moment)
    ]
    sent = 0
    for dispute, order, due, recipients in candidates:
        # Claimed first, so neither a second run nor a crash halfway reminds it twice.
        if not await claim_reminder(session, dispute.id, due):
            continue
        for account_id in recipients:
            account = await session.get(Account, account_id)
            if account is None:
                continue
            await notify(
                session,
                account,
                NotificationKind.DISPUTE_EVIDENCE_REMINDER,
                "Dispute evidence is due soon",
                f"The period for evidence in the dispute on “{title_of(order)}” ends on "
                f"{kyiv_time(due)}. Add yours on the order page before then; the moderator "
                "decides after that.",
                f"/orders/{order.id}",
            )
            sent += 1
    return sent


async def _tell_participants(
    session: AsyncSession, order: Order, kind: NotificationKind, title: str, body: str
) -> None:
    """In the app and by email, after the commit, so a mail outage never undoes the step."""
    await events.to_customer(session, order, kind, title, body)
    await events.to_provider(session, order, kind, title, body)
