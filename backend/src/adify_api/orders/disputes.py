"""FR-052 (ADY-030): either participant disputes an order with a written explanation.

The FR-053 state machine (ADY-027) decides whether the order can be disputed: it must be in
progress, or in review before the automatic-completion deadline. Once disputed, only a
moderator can change it (FR-051). Notifying the other participant and their counter-evidence
are ADY-031.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.core import storage
from adify_api.orders.dispute_models import OrderDispute
from adify_api.orders.errors import OrderError
from adify_api.orders.models import Order, OrderEvidence
from adify_api.orders.state_machine import OrderAction, check_transition
from adify_api.orders.work import prepare_evidence_files
from adify_api.platform_settings.service import current_settings

# The SRS sets no length; the same as an evidence note.
EXPLANATION_LIMIT = 2000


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
