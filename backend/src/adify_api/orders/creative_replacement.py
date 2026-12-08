"""ADY-064 (FR-044, FR-120, FR-121): replacing a creative after work has started.

The customer proposes a new creative for one in effect. The proposal is validated against
the order's requirements snapshot like any upload; a failing one is not stored and changes
nothing. A passing one waits for the provider, who may agree, so it takes effect as a new
version, or decline, even when most of the work is done, so the previous creative stays in
effect. Neither answer changes the order's state. Replacements are open while the order is
in progress or in review and blocked for both participants while it is disputed.
"""

import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.core import storage
from adify_api.orders.creative_checks import Inspection
from adify_api.orders.creative_upload import candidate, content, inspect, store
from adify_api.orders.creatives import (
    REPLACEMENT_BLOCKED_BY_DISPUTE,
    REPLACEMENT_STATES,
    creatives_in_effect,
    pending_replacement,
)
from adify_api.orders.models import (
    CreativeReplacement,
    Order,
    OrderCreative,
    OrderStatus,
    ReplacementStatus,
)
from adify_api.orders.service import OrderError

# Each request keeps its proposal as history; this bounds what one order can store.
REPLACEMENT_LIMIT = 20
REASON_LIMIT = 2000


async def _lock_open_order(session: AsyncSession, order: Order) -> None:
    # Both participants act on the same order; the row lock serializes their clicks.
    await session.refresh(order, with_for_update=True)
    if order.status == OrderStatus.DISPUTED:
        raise OrderError(409, "order_disputed", REPLACEMENT_BLOCKED_BY_DISPUTE)
    if order.status not in REPLACEMENT_STATES:
        raise OrderError(
            409,
            "creative_replacement_closed",
            "Creatives can be replaced only while the work is in progress or in review.",
        )


async def request_replacement(
    session: AsyncSession,
    order: Order,
    account: Account,
    creative_id: uuid.UUID,
    file: tuple[str, bytes] | None,
    text: str | None,
    reason: str | None,
) -> Inspection:
    """The customer proposes a replacement; it is stored only if every check passes."""
    if account.id != order.customer_id:
        raise OrderError(403, "not_order_customer", "Only the customer can replace creatives.")
    await _lock_open_order(session, order)
    if pending_replacement(order):
        raise OrderError(
            409,
            "creative_replacement_pending",
            "The provider has not answered your last replacement request yet.",
        )
    if len(order.creative_replacements) >= REPLACEMENT_LIMIT:
        raise OrderError(
            409,
            "too_many_creative_replacements",
            f"An order can have at most {REPLACEMENT_LIMIT} replacement requests.",
        )
    if not any(c.id == creative_id for c in order.creatives):
        raise OrderError(404, "creative_not_found", "This creative could not be found.")
    if not any(c.id == creative_id for c in creatives_in_effect(order)):
        raise OrderError(
            409, "creative_already_replaced", "This creative has already been replaced."
        )
    reason = (reason or "").strip() or None
    if reason and len(reason) > REASON_LIMIT:
        raise OrderError(
            422,
            "replacement_reason_too_long",
            f"Keep the reason within {REASON_LIMIT:,} characters.",
        )

    upload = candidate(file, text)
    inspection = await inspect(session, order, upload)
    if not inspection.passed:
        return inspection

    replacement = CreativeReplacement(
        id=uuid.uuid4(),
        order_id=order.id,
        creative_id=creative_id,
        reason=reason,
        status=ReplacementStatus.PENDING,
        requested_by=account,
        requested_at=datetime.now(UTC),
        **content(upload, inspection),
    )
    await store(
        session,
        replacement.id,
        upload.data,
        lambda: order.creative_replacements.append(replacement),
    )
    return inspection


async def answer_replacement(
    session: AsyncSession,
    order: Order,
    account: Account,
    replacement_id: uuid.UUID,
    *,
    agree: bool,
) -> Order:
    """The provider agrees, so the proposal takes effect as a new version, or declines."""
    if account.id != order.provider_id:
        raise OrderError(
            403, "not_order_provider", "Only the provider can answer a replacement request."
        )
    await _lock_open_order(session, order)
    replacement = next((r for r in order.creative_replacements if r.id == replacement_id), None)
    if replacement is None:
        raise OrderError(
            404, "creative_replacement_not_found", "This replacement request does not exist."
        )
    if replacement.status != ReplacementStatus.PENDING:
        raise OrderError(
            409, "creative_replacement_answered", "This replacement request is already closed."
        )
    now = datetime.now(UTC)
    replacement.answered_by = account
    replacement.answered_at = now
    if not agree:
        replacement.status = ReplacementStatus.DECLINED
        await session.commit()
        return order

    creative = OrderCreative(
        id=uuid.uuid4(),
        order_id=order.id,
        version=len(order.creatives) + 1,
        created_at=now,
        text=replacement.text,
        filename=replacement.filename,
        content_type=replacement.content_type,
        size=replacement.size,
        checksum=replacement.checksum,
        width=replacement.width,
        height=replacement.height,
        duration_seconds=replacement.duration_seconds,
        report=replacement.report,
    )
    data = None
    if replacement.filename is not None:
        path = storage.path_of(replacement.id)
        if not path.is_file():
            raise OrderError(
                409,
                "creative_replacement_file_missing",
                "The proposed file is no longer available. Ask the customer to send it again.",
            )
        data = path.read_bytes()

    def take_effect() -> None:
        order.creatives.append(creative)
        replacement.status = ReplacementStatus.AGREED
        replacement.agreed_at = now
        replacement.new_creative = creative

    # The proposal keeps its own copy, so the request stays downloadable as history.
    await store(session, creative.id, data, take_effect)
    return order


def replacement_file(order: Order, replacement_id: uuid.UUID) -> CreativeReplacement:
    replacement = next((r for r in order.creative_replacements if r.id == replacement_id), None)
    if replacement is None or replacement.filename is None:
        raise OrderError(
            404, "creative_replacement_not_found", "This replacement request does not exist."
        )
    return replacement
