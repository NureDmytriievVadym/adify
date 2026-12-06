"""FR-099 (ADY-033): chargebacks handled through monobank's chargeback process.

A cardholder disputes a card payment with their bank, and monobank runs the chargeback.
Adify only records it: an administrator enters the chargeback monobank reported for a
charged order (for now also the way to simulate one), which freezes the order's funds and
blocks its payout; marking it resolved unfreezes them. Both steps are audited. The order's
own state does not change: this is separate from Adify's order disputes (ADY-030).
"""

import uuid
from datetime import datetime

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.audit import service as audit
from adify_api.audit.models import AuditEntry
from adify_api.chargebacks.models import Chargeback, ChargebackStatus
from adify_api.orders.models import Order
from adify_api.payments.models import Payment, PaymentStatus
from adify_api.payouts.service import freeze_payout, unfreeze_payout

# The most recent charged orders the administrator page offers for a chargeback.
CHARGEABLE_LIMIT = 50


class ChargebackError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


async def _charged_payment(session: AsyncSession, order: Order) -> Payment | None:
    """The payment Mono charged when work started; only charged money can be charged back."""
    return await session.scalar(
        select(Payment)
        .where(Payment.order_id == order.id, Payment.status == PaymentStatus.SUCCESS)
        .order_by(Payment.created_at.desc())
    )


async def open_chargeback(
    session: AsyncSession, order_id: uuid.UUID, admin: Account, reason: str, now: datetime
) -> Chargeback:
    """Record monobank's chargeback: the order's funds are frozen and its payout blocked."""
    order = await session.get(Order, order_id, with_for_update=True)
    if order is None:
        raise ChargebackError(404, "order_not_found", "This order could not be found.")
    payment = await _charged_payment(session, order)
    if payment is None:
        raise ChargebackError(
            409,
            "order_not_charged",
            "Only a charged order can have a chargeback. This order's payment was not charged.",
        )
    if order.funds_frozen:
        raise ChargebackError(409, "chargeback_open", "This order already has an open chargeback.")
    chargeback = Chargeback(
        id=uuid.uuid4(),
        order_id=order.id,
        payment_id=payment.id,
        amount=payment.amount,
        reason=reason,
        status=ChargebackStatus.OPEN,
        opened_by_id=admin.id,
        opened_by=admin,
        opened_at=now,
    )
    order.chargebacks.append(chargeback)
    freeze_payout(order)
    audit.record(
        session,
        admin,
        "chargeback.opened",
        "chargeback",
        str(chargeback.id),
        {"order_id": str(order.id), "amount": str(payment.amount), "reason": reason},
        at=now,
    )
    await session.commit()
    return chargeback


async def resolve_chargeback(
    session: AsyncSession, chargeback_id: uuid.UUID, admin: Account, note: str, now: datetime
) -> Chargeback:
    """monobank closed the chargeback: the funds are unfrozen and the payout is due again."""
    chargeback = await session.get(Chargeback, chargeback_id, with_for_update=True)
    if chargeback is None:
        raise ChargebackError(404, "chargeback_not_found", "This chargeback could not be found.")
    if chargeback.status == ChargebackStatus.RESOLVED:
        raise ChargebackError(409, "chargeback_resolved", "This chargeback is already resolved.")
    order = await session.get(Order, chargeback.order_id, with_for_update=True)
    chargeback.status = ChargebackStatus.RESOLVED
    chargeback.resolved_by_id = admin.id
    chargeback.resolved_by = admin
    chargeback.resolved_at = now
    chargeback.resolution_note = note
    unfreeze_payout(order, now)
    audit.record(
        session,
        admin,
        "chargeback.resolved",
        "chargeback",
        str(chargeback.id),
        {"order_id": str(order.id), "note": note},
        at=now,
    )
    await session.commit()
    return chargeback


async def list_chargebacks(session: AsyncSession) -> list[tuple[Chargeback, Order]]:
    """Every chargeback with its order, open ones first, newest first within each group."""
    rows = await session.execute(
        select(Chargeback, Order)
        .join(Order, Order.id == Chargeback.order_id)
        .order_by(Chargeback.status != ChargebackStatus.OPEN, Chargeback.opened_at.desc())
    )
    return [(chargeback, order) for chargeback, order in rows.all()]


async def audit_entries(session: AsyncSession, chargeback_ids: list[str]) -> list[AuditEntry]:
    if not chargeback_ids:
        return []
    entries = await session.scalars(
        select(AuditEntry)
        .where(AuditEntry.target_type == "chargeback", AuditEntry.target_id.in_(chargeback_ids))
        .order_by(AuditEntry.created_at)
    )
    return list(entries)


async def chargeable_orders(session: AsyncSession) -> list[tuple[Order, Payment]]:
    """The latest charged orders without an open chargeback, for the administrator page."""
    open_chargeback = exists().where(
        Chargeback.order_id == Order.id, Chargeback.status == ChargebackStatus.OPEN
    )
    rows = await session.execute(
        select(Order, Payment)
        .join(Payment, Payment.order_id == Order.id)
        .where(Payment.status == PaymentStatus.SUCCESS, ~open_chargeback)
        .order_by(Order.work_started_at.desc().nulls_last(), Order.created_at.desc())
        .limit(CHARGEABLE_LIMIT)
    )
    return [(order, payment) for order, payment in rows.all()]
