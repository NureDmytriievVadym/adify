"""FR-057, FR-093–FR-095 (ADY-028): paying the provider for a done order.

When the customer accepts the work, the order gets one payout record: the price less the
platform fee fixed when the order was created, due 1–2 business days later. A provider
without a payout IBAN still gets the record; it is scheduled once they save one.

How the money is actually sent is still open (FR-058), so a payout stays scheduled.
"""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account, AccountRole
from adify_api.orders.fees import platform_fee, provider_payout
from adify_api.orders.models import Order
from adify_api.payouts.models import Payout, PayoutStatus

# Business days are counted on the calendar of the platform's users.
KYIV = ZoneInfo("Europe/Kyiv")
# FR-094: the payout is due on the second business day after the order is done.
PAYOUT_BUSINESS_DAYS = 2


class PayoutError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


def add_business_days(day: date, count: int) -> date:
    """The ``count``-th Monday-to-Friday day after ``day``; public holidays are not known."""
    while count:
        day += timedelta(days=1)
        if day.weekday() < 5:
            count -= 1
    return day


def payout_date(moment: datetime) -> date:
    return add_business_days(moment.astimezone(KYIV).date(), PAYOUT_BUSINESS_DAYS)


def schedule_payout(order: Order, now: datetime) -> Payout:
    """Create the order's payout in the transaction that marks it done."""
    iban = order.provider.payout_iban
    payout = Payout(
        order_id=order.id,
        provider_id=order.provider_id,
        amount=provider_payout(order),
        platform_fee=platform_fee(order),
        commission_percent=order.commission_percent,
        iban=iban,
        status=PayoutStatus.SCHEDULED if iban else PayoutStatus.AWAITING_IBAN,
        scheduled_for=payout_date(now) if iban else None,
        created_at=now,
    )
    order.payout = payout
    return payout


async def set_payout_iban(
    session: AsyncSession, account: Account, iban: str, now: datetime
) -> Account:
    """FR-093: save the provider's IBAN; payouts not yet sent go to it from now on."""
    if account.role != AccountRole.PROVIDER:
        raise PayoutError(403, "not_provider", "Only providers receive payouts.")
    account.payout_iban = iban
    unsent = await session.scalars(
        select(Payout)
        .where(
            Payout.provider_id == account.id,
            Payout.status.in_([PayoutStatus.AWAITING_IBAN, PayoutStatus.SCHEDULED]),
        )
        .with_for_update()
    )
    for payout in unsent:
        payout.iban = iban
        if payout.status == PayoutStatus.AWAITING_IBAN:
            payout.status = PayoutStatus.SCHEDULED
            payout.scheduled_for = payout_date(now)
    await session.commit()
    return account
