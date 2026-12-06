"""FR-113: what the platform withholds from an order and what reaches the provider."""

from decimal import ROUND_HALF_UP, Decimal

from adify_api.orders.models import Order

CENT = Decimal("0.01")


def platform_fee(order: Order) -> Decimal:
    """The order's commission in UAH, rounded half up to the kopiyka."""
    return (order.price * order.commission_percent / 100).quantize(CENT, ROUND_HALF_UP)


def provider_payout(order: Order) -> Decimal:
    """The order price less the platform fee; ``payouts.service`` pays it out (ADY-028)."""
    return order.price - platform_fee(order)
