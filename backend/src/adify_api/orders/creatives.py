"""FR-124: work starts only with a validated creative when the order needs one.

Only creatives that passed validation are stored (ADY-055, ``creative_upload``), so any
stored creative counts. Whether an order needs one is recorded in its requirements snapshot
at creation; orders created before ADY-055 never ask for creatives.

ADY-064: after work starts, the customer may ask to replace a creative in effect; it is
replaced only when the provider agrees (``creative_replacement``).
"""

import uuid

from adify_api.listings.models import ListingType
from adify_api.orders.models import (
    CreativeReplacement,
    Order,
    OrderCreative,
    OrderStatus,
    ReplacementStatus,
)

NO_VALIDATED_CREATIVE = "No validated creative"
REPLACEMENT_BLOCKED_BY_DISPUTE = "Creatives cannot be replaced while the order is disputed."

# SRS FR-124 does not list them: these are the placements where the customer's banner, post
# or overlay is what gets published. Articles and video integrations are made by the provider.
CREATIVE_CATEGORIES = frozenset(
    {"website-banners", "social-media-posts", "stream-ads", "in-app-mobile-ads"}
)
# FR-120: the first upload happens before the provider first starts work.
UPLOAD_STATES = frozenset({OrderStatus.AWAITING_PAYMENT, OrderStatus.PAID})
# ADY-064: replacements while work goes on. "Awaiting an additional payment" belongs here
# too once that state exists (ADY-027); a disputed order never allows them.
REPLACEMENT_STATES = frozenset({OrderStatus.IN_PROGRESS, OrderStatus.IN_REVIEW})


def snapshot_requires_creatives(listing_type: ListingType, category: str) -> bool:
    return listing_type == ListingType.OFFER and category in CREATIVE_CATEGORIES


def requires_creatives(order: Order) -> bool:
    """Whether the order's requirements snapshot asks the customer for creatives."""
    return bool(order.requirements.get("requires_creatives", False))


def has_validated_creative(order: Order) -> bool:
    """Whether a creative attached to the order passed validation."""
    return bool(order.creatives)


def can_upload_creative(order: Order, account_id: uuid.UUID) -> bool:
    return order.customer_id == account_id and order.status in UPLOAD_STATES


def work_start_blocker(order: Order) -> str | None:
    """Why the provider cannot start work yet because of creatives, or ``None``."""
    if requires_creatives(order) and not has_validated_creative(order):
        return NO_VALIDATED_CREATIVE
    return None


def pending_replacement(order: Order) -> CreativeReplacement | None:
    return next(
        (r for r in order.creative_replacements if r.status == ReplacementStatus.PENDING), None
    )


def replacements_by_creative(order: Order) -> dict[uuid.UUID, CreativeReplacement]:
    """The agreed replacement that superseded each replaced creative."""
    return {
        r.creative_id: r
        for r in order.creative_replacements
        if r.status == ReplacementStatus.AGREED
    }


def creatives_in_effect(order: Order) -> list[OrderCreative]:
    replaced = replacements_by_creative(order)
    return [c for c in order.creatives if c.id not in replaced]


def can_request_replacement(order: Order, account_id: uuid.UUID) -> bool:
    """Whether the viewer can ask to replace a creative now."""
    return (
        order.customer_id == account_id
        and order.status in REPLACEMENT_STATES
        and pending_replacement(order) is None
        and bool(creatives_in_effect(order))
    )


def replacement_blocker(order: Order) -> str | None:
    """Why neither participant can request or answer a replacement, or ``None``."""
    if order.status == OrderStatus.DISPUTED and order.creatives:
        return REPLACEMENT_BLOCKED_BY_DISPUTE
    return None
