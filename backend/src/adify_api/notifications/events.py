"""ADY-065: tell the other participant what just happened to their order or chat.

FR-128 lists these events for Android push; these are their in-app and email copies
(COM-003 leaves other notifications TBD). Each call runs after the change is committed,
and a delivery failure is recorded on the notification, never raised to the caller.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.notifications import push
from adify_api.notifications.service import notify

# A chat push shows the start of the message, like a messenger does.
PREVIEW_LENGTH = 120


def _day(moment: datetime) -> str:
    return f"{moment:%B} {moment.day}, {moment.year}"


def uah(amount: Decimal) -> str:
    return f"{amount:,.0f} UAH" if amount == amount.to_integral() else f"{amount:,.2f} UAH"


async def _send(
    session: AsyncSession, account_id: uuid.UUID, kind: str, title: str, body: str, link: str
) -> None:
    account = await session.get(Account, account_id)
    if account is not None:
        await notify(session, account, kind, title, body, link)


async def chat_started(
    session: AsyncSession,
    *,
    chat_id: uuid.UUID,
    owner_id: uuid.UUID,
    listing: str,
    starter: Account,
) -> None:
    await _send(
        session,
        owner_id,
        "chat_started",
        "New chat about your listing",
        f"{starter.display_name} started a chat about “{listing}”. Reply to agree on the details.",
        f"/chats/{chat_id}",
    )


def message_preview(text: str, has_attachments: bool) -> str:
    text = " ".join(text.split())
    if not text:
        return "Sent an attachment" if has_attachments else ""
    return text if len(text) <= PREVIEW_LENGTH else text[: PREVIEW_LENGTH - 1].rstrip() + "…"


async def chat_message(
    session: AsyncSession,
    *,
    chat_id: uuid.UUID,
    participant_ids: list[uuid.UUID],
    author: Account,
    text: str,
    has_attachments: bool,
) -> None:
    """ADY-060 (FR-128): a new message is pushed to the other participant. It is a push only:
    the chat itself shows unread messages, so there is no in-app notification or email."""
    recipients = [account_id for account_id in participant_ids if account_id != author.id]
    if not recipients:
        return
    await push.push_to_accounts(
        session,
        recipients,
        push.PushMessage(
            push.CHAT_MESSAGE,
            author.display_name,
            message_preview(text, has_attachments),
            f"/chats/{chat_id}",
        ),
    )


async def order_created(session: AsyncSession, *, order, listing: str, owner: Account) -> None:
    customer_pays = order.customer_id != owner.id
    await _send(
        session,
        order.customer_id if customer_pays else order.provider_id,
        "order_created",
        "New order for you",
        f"{owner.display_name} created an order for “{listing}” at {uah(order.price)}. "
        + (
            "Pay it so the provider can start work."
            if customer_pays
            else "The customer pays next; you start work once it is paid."
        ),
        f"/orders/{order.id}",
    )


async def order_paid(session: AsyncSession, *, order, listing: str, start_by: datetime) -> None:
    await _send(
        session,
        order.provider_id,
        "order_paid",
        "Your order was paid",
        f"The customer paid {uah(order.price)} for “{listing}”. Mono holds the funds until "
        f"you start work. Start by {_day(start_by)}, or the order is canceled.",
        f"/orders/{order.id}",
    )


async def to_customer(session: AsyncSession, order, kind: str, title: str, body: str) -> None:
    await _send(session, order.customer_id, kind, title, body, f"/orders/{order.id}")


async def to_provider(session: AsyncSession, order, kind: str, title: str, body: str) -> None:
    await _send(session, order.provider_id, kind, title, body, f"/orders/{order.id}")


def title_of(order) -> str:
    return order.listing.title if order.listing is not None else "your order"


def _other_participant(order, account_id: uuid.UUID) -> uuid.UUID:
    return order.provider_id if account_id == order.customer_id else order.customer_id


async def price_change_proposed(session: AsyncSession, *, order, change) -> None:
    """ADY-060 (FR-128, FR-045): the other participant is asked to answer a new price."""
    await _send(
        session,
        _other_participant(order, change.proposed_by_id),
        "price_change_proposed",
        "A new price was proposed",
        f"{change.proposed_by.display_name} proposed changing the price of “{title_of(order)}” "
        f"from {uah(change.old_price)} to {uah(change.new_price)}. Accept or decline it on "
        "the order page.",
        f"/orders/{order.id}",
    )


async def price_change_accepted(session: AsyncSession, *, order, change) -> None:
    money = ""
    if change.amount_due:
        money = f" The customer pays the difference of {uah(change.amount_due)} next."
    elif change.refunded_amount:
        money = f" {uah(change.refunded_amount)} goes back to the customer's card."
    await _send(
        session,
        change.proposed_by_id,
        "price_change_accepted",
        "Your new price was accepted",
        f"{change.answered_by.display_name} accepted {uah(change.new_price)} as the new price "
        f"of “{title_of(order)}”.{money}",
        f"/orders/{order.id}",
    )


async def price_change_declined(session: AsyncSession, *, order, change) -> None:
    await _send(
        session,
        change.proposed_by_id,
        "price_change_declined",
        "Your new price was declined",
        f"{change.answered_by.display_name} declined changing the price of “{title_of(order)}” "
        f"to {uah(change.new_price)}. The agreed price stays {uah(order.price)}.",
        f"/orders/{order.id}",
    )
