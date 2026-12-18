"""FR-113: what the platform withholds from an order and what reaches the provider.

Both follow the agreed price, so an accepted price change (ADY-024) changes them too; the
commission percent stays the one fixed when the order was created. A moderator's decision on
a dispute (FR-054) can return part or all of the price to the customer; the fee is then taken
only from what the provider keeps.
"""

from decimal import ROUND_HALF_UP, Decimal

from adify_api.orders.models import DisputeOutcome, Order

CENT = Decimal("0.01")


def fee_on(price: Decimal, commission_percent: Decimal) -> Decimal:
    """The commission on ``price`` in UAH, rounded half up to the kopiyka."""
    return (price * commission_percent / 100).quantize(CENT, ROUND_HALF_UP)


def provider_share(order: Order) -> Decimal:
    """What of the price stays with the provider before the platform fee.

    ADY-029: a full refund leaves nothing. ADY-032: a split leaves the price less the
    customer's part, and a full release the whole price.
    """
    if order.dispute_outcome == DisputeOutcome.FULL_REFUND:
        return Decimal("0.00")
    return order.price - (order.dispute_refund_amount or Decimal("0.00"))


def platform_fee(order: Order) -> Decimal:
    """The order's commission in UAH, rounded half up to the kopiyka."""
    return fee_on(provider_share(order), order.commission_percent)


def provider_payout(order: Order) -> Decimal:
    """The provider's share less the platform fee; ``payouts.service`` pays it out (ADY-028)."""
    share = provider_share(order)
    return share - fee_on(share, order.commission_percent)


def split_refund(price: Decimal, provider_percent: int) -> Decimal:
    """ADY-032: the customer's part of a split, the price less the provider's percent of it
    rounded half up to the kopiyka, so the two parts always add up to the price."""
    return price - (price * provider_percent / 100).quantize(CENT, ROUND_HALF_UP)
