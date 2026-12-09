"""FR-052 (ADY-030): either participant disputes an order with a written explanation.

The FR-053 state machine (ADY-027) decides whether the order can be disputed: it must be in
progress, or in review before the automatic-completion deadline. Once disputed, only a
moderator can change it (FR-051). Notifying the other participant and their counter-evidence
are ADY-031.

ADY-029 adds the one moderator decision it needs: resolving the dispute with a full refund.
The other outcomes of FR-054 (full payout, a split) are ADY-032.
"""

import logging
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.core import storage
from adify_api.orders.dispute_models import OrderDispute
from adify_api.orders.errors import OrderError
from adify_api.orders.models import DisputeOutcome, Order, OrderEvidence
from adify_api.orders.price_changes import close_pending_price_change
from adify_api.orders.state_machine import OrderAction, check_transition
from adify_api.orders.work import prepare_evidence_files
from adify_api.payments import refunds
from adify_api.payments.models import RefundReason
from adify_api.payments.mono import MonoClient, MonoError
from adify_api.platform_settings.service import current_settings

logger = logging.getLogger(__name__)

# The SRS sets no length; the same as an evidence note.
EXPLANATION_LIMIT = 2000
NOTE_LIMIT = 2000


async def find_dispute(session: AsyncSession, order: Order) -> OrderDispute | None:
    return await session.scalar(select(OrderDispute).where(OrderDispute.order_id == order.id))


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
    )
    saved: list[uuid.UUID] = []
    try:
        for item, (_, data) in zip(prepared, files, strict=True):
            await storage.save(item.id, data)
            saved.append(item.id)
        if evidence is not None:
            order.evidence.append(evidence)
        session.add(dispute)
        order.status = target
        await session.commit()
    except Exception:
        await session.rollback()
        for file_id in saved:
            await storage.remove(file_id)
        raise
    return dispute


async def staff_order(session: AsyncSession, order_id: uuid.UUID) -> Order:
    """A moderator reaches any order; participants use ``orders.service.get_order``."""
    order = await session.get(Order, order_id)
    if order is None:
        raise OrderError(404, "order_not_found", "This order could not be found.")
    return order


async def resolve_with_full_refund(
    session: AsyncSession, order: Order, moderator: Account, note: str, mono: MonoClient | None
) -> Order:
    """FR-054 subset (ADY-029): a moderator ends a dispute by refunding the customer in full.

    Mono returns every charged payment by its charged amount and releases any hold still in
    place. The order becomes done (FR-053) only after Mono accepted every refund; a Mono
    failure keeps the refunds it already accepted and leaves the order disputed, so the
    moderator can try again and only the rest is refunded.
    """
    await session.refresh(order, with_for_update=True)
    target = check_transition(order, OrderAction.RESOLVE_DISPUTE, moderator)
    note = note.strip()
    if not note:
        raise OrderError(422, "resolution_note_required", "Explain the decision.")
    if len(note) > NOTE_LIMIT:
        raise OrderError(
            422,
            "resolution_note_too_long",
            f"Keep the explanation within {NOTE_LIMIT:,} characters.",
        )
    outstanding = await refunds.money_to_return(session, order)
    if not outstanding and not order.refunds:
        raise OrderError(409, "nothing_to_refund", "Mono holds no money of this order.")
    if outstanding:
        if mono is None:
            raise OrderError(
                503,
                "payments_unavailable",
                "Payments are not available right now. Try again later.",
            )
        try:
            await refunds.return_funds(session, order, mono, RefundReason.DISPUTE_REFUND)
        except MonoError as error:
            await session.commit()  # keep what Mono already did; the order stays disputed
            logger.error("Refunding disputed order %s failed: %s", order.id, error)
            raise OrderError(
                502, "payment_provider_error", "Mono could not refund the payment. Try again."
            ) from None

    now = datetime.now(UTC)
    dispute = await find_dispute(session, order)
    if dispute is not None:
        dispute.resolved_at = now
        dispute.resolved_by = moderator
        dispute.resolution_note = note
    order.status = target
    order.dispute_outcome = DisputeOutcome.FULL_REFUND
    # ADY-024: a done order takes no more price changes; an unanswered one is closed.
    close_pending_price_change(order, now)
    refunded = sum(
        (r.amount for r in order.refunds if r.reason == RefundReason.DISPUTE_REFUND),
        start=Decimal("0.00"),
    )
    audit.record(
        session,
        moderator,
        "dispute.resolved",
        "order",
        str(order.id),
        {"outcome": DisputeOutcome.FULL_REFUND.value, "refunded": str(refunded), "note": note},
        at=now,
    )
    await session.commit()
    return order
