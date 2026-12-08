"""FR-126 (ADY-058): the customer's destination link and the UTM tracking link built from it.

The destination link is stored as the customer entered it. The tracking link is derived on
every read, so it always reflects the order's category and identifier and never goes stale.
"""

import re
import uuid
from urllib.parse import quote, unquote_plus, urlsplit, urlunsplit

from pydantic_core import PydanticCustomError

from adify_api.orders.models import Order, OrderStatus

MAX_LENGTH = 2048
UTM_SOURCE = "adify"
UTM_KEYS = frozenset({"utm_source", "utm_medium", "utm_campaign"})
# Whitespace and control characters never belong in a link; browsers would silently drop them.
FORBIDDEN = re.compile(r"[\s\x00-\x1f\x7f]")
# The link stays editable while the order is alive. A dispute freezes what the parties agreed
# (SRS §3.2.8), and a finished or ended order has nothing left to advertise.
LOCKED_STATUSES = frozenset(
    {OrderStatus.DISPUTED, OrderStatus.DONE, OrderStatus.CANCELED, OrderStatus.REJECTED}
)


def can_edit_destination(order: Order, account_id: uuid.UUID) -> bool:
    """Only the order's customer may set the link, and only while the order is not locked."""
    return order.customer_id == account_id and order.status not in LOCKED_STATUSES


def check_destination_url(value: str) -> str:
    """Return the link if it is an acceptable destination, else raise a 422-style error."""
    if len(value) > MAX_LENGTH:
        raise PydanticCustomError(
            "destination_too_long", "The link can be at most 2,048 characters long."
        )
    parts = urlsplit(value)
    if parts.scheme.lower() != "https":
        raise PydanticCustomError(
            "destination_not_https", "Enter a link that starts with https://."
        )
    try:
        port = parts.port
    except ValueError:
        port = -1
    # Credentials in a link (https://user:pass@host) would be shared with every ad viewer.
    if FORBIDDEN.search(value) or not parts.hostname or port == -1 or "@" in parts.netloc:
        raise PydanticCustomError(
            "destination_invalid", "Enter a valid link, for example https://example.com/page."
        )
    return value


def tracking_url(destination_url: str, category: str, order_id: uuid.UUID) -> str:
    """The destination link with ``utm_source=adify``, ``utm_medium=<category>`` and
    ``utm_campaign=<order id>``. Other query parameters and the fragment are kept; UTM
    parameters already on the link are replaced so attribution is always Adify's."""
    parts = urlsplit(destination_url)
    kept = [
        item
        for item in parts.query.split("&")
        if item and unquote_plus(item.split("=", 1)[0]).lower() not in UTM_KEYS
    ]
    utm = [
        f"utm_source={quote(UTM_SOURCE, safe='')}",
        f"utm_medium={quote(category, safe='')}",
        f"utm_campaign={order_id}",
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path or "/", "&".join(kept + utm), parts.fragment)
    )
