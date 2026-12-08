"""FR-113: what the platform withholds from an order and what reaches the provider."""

from decimal import ROUND_HALF_UP, Decimal

from adify_api.orders.models import DisputeOutcome, Order

CENT = Decimal("0.01")


def platform_fee(order: Order) -> Decimal:
    """The order's commission in UAH, rounded half up to the kopiyka.

    ADY-029: an order a moderator resolved with a full refund earns no fee and no payout.
    """
    if order.dispute_outcome == DisputeOutcome.FULL_REFUND:
        return Decimal("0.00")
    return (order.price * order.commission_percent / 100).quantize(CENT, ROUND_HALF_UP)


def provider_payout(order: Order) -> Decimal:
    """The order price less the platform fee; the payout itself is ADY-028."""
    if order.dispute_outcome == DisputeOutcome.FULL_REFUND:
        return Decimal("0.00")
    return order.price - platform_fee(order)
