"""FR-113: what the platform withholds from an order and what reaches the provider.

Both follow the agreed price, so an accepted price change (ADY-024) changes them too; the
commission percent stays the one fixed when the order was created.
"""

from decimal import ROUND_HALF_UP, Decimal

from adify_api.orders.models import DisputeOutcome, Order

CENT = Decimal("0.01")


def fee_on(price: Decimal, commission_percent: Decimal) -> Decimal:
    """The commission on ``price`` in UAH, rounded half up to the kopiyka."""
    return (price * commission_percent / 100).quantize(CENT, ROUND_HALF_UP)


def platform_fee(order: Order) -> Decimal:
    """The order's commission in UAH, rounded half up to the kopiyka.

    ADY-029: an order a moderator resolved with a full refund earns no fee and no payout.
    """
    if order.dispute_outcome == DisputeOutcome.FULL_REFUND:
        return Decimal("0.00")
    return fee_on(order.price, order.commission_percent)


def provider_payout(order: Order) -> Decimal:
    """The order price less the platform fee; ``payouts.service`` pays it out (ADY-028)."""
    if order.dispute_outcome == DisputeOutcome.FULL_REFUND:
        return Decimal("0.00")
    return order.price - platform_fee(order)
