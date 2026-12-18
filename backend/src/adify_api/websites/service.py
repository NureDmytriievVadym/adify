import ipaddress
import re
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.websites import dns
from adify_api.websites.models import ConnectedWebsite, WebsiteStatus
from adify_api.websites.schemas import WebsiteResponse

# The SRS leaves the token lifetime open; a week is the interim rule. An expired token is
# replaced on request, and an already verified website keeps its status.
TOKEN_LIFETIME = timedelta(days=7)
TXT_PREFIX = "adify-site-verification="
# A repeated click inside this window is refused instead of querying DNS again.
CHECK_COOLDOWN = timedelta(seconds=10)

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class WebsiteError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


def _invalid(msg: str) -> WebsiteError:
    return WebsiteError(422, "invalid_domain", msg)


def normalize_domain(raw: str) -> str:
    """The host name of a domain or address the user typed, as DNS stores it."""
    value = raw.strip()
    if not value:
        raise _invalid("Enter your website's domain, such as example.com.")
    try:
        host = urlsplit(value if "://" in value else f"//{value}").hostname
    except ValueError:
        host = None
    if not host:
        raise _invalid("Enter a domain such as example.com, without spaces.")
    host = host.rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise _invalid("Enter a domain name, not an IP address.")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        raise _invalid("This domain name is not valid.") from None
    labels = host.split(".")
    if (
        len(labels) < 2
        or len(host) > 253
        or not all(_LABEL.match(label) for label in labels)
        or labels[-1].isdigit()
    ):
        raise _invalid("Enter a full domain such as example.com.")
    return host


def _new_token() -> str:
    return secrets.token_hex(16)


def _aware(moment: datetime | None) -> datetime | None:
    # SQLite in the tests returns naive timestamps; PostgreSQL keeps the zone.
    if moment is None or moment.tzinfo:
        return moment
    return moment.replace(tzinfo=UTC)


def to_response(website: ConnectedWebsite, now: datetime | None = None) -> WebsiteResponse:
    now = now or datetime.now(UTC)
    expired = website.status != WebsiteStatus.VERIFIED and _aware(website.token_expires_at) <= now
    return WebsiteResponse(
        id=website.id,
        domain=website.domain,
        status=website.status,
        txt_record_name=website.domain,
        txt_record_value=TXT_PREFIX + website.token,
        token_expires_at=_aware(website.token_expires_at),
        token_expired=expired,
        verified_at=_aware(website.verified_at),
        last_checked_at=_aware(website.last_checked_at),
        last_check_result=website.last_check_result,
        created_at=website.created_at,
    )


async def list_websites(session: AsyncSession, account: Account) -> list[ConnectedWebsite]:
    return list(
        await session.scalars(
            select(ConnectedWebsite)
            .where(ConnectedWebsite.account_id == account.id)
            .order_by(ConnectedWebsite.created_at, ConnectedWebsite.domain)
        )
    )


async def get_website(
    session: AsyncSession, account: Account, website_id: uuid.UUID
) -> ConnectedWebsite:
    website = await session.get(ConnectedWebsite, website_id)
    # Another user's website reads as missing, so ids reveal nothing.
    if website is None or website.account_id != account.id:
        raise WebsiteError(404, "website_not_found", "This website is not connected to you.")
    return website


async def add_website(session: AsyncSession, account: Account, raw_domain: str) -> ConnectedWebsite:
    domain = normalize_domain(raw_domain)
    website = ConnectedWebsite(
        account_id=account.id,
        domain=domain,
        token=_new_token(),
        token_expires_at=datetime.now(UTC) + TOKEN_LIFETIME,
        status=WebsiteStatus.PENDING,
    )
    session.add(website)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise WebsiteError(
            409, "website_already_added", f"You have already added {domain}."
        ) from None
    await session.refresh(website)
    return website


async def remove_website(session: AsyncSession, website: ConnectedWebsite) -> None:
    """FR-108: forget a website, verified or not. Adding it again starts from a new token.

    Nothing else keeps the website: the publication-URL check (FR-127) reads the user's
    current verified websites each time, so a removed domain stops matching at once. Results
    already stored for earlier orders stay as they were when they were checked.
    """
    await session.delete(website)
    await session.commit()


async def reissue_token(session: AsyncSession, website: ConnectedWebsite) -> ConnectedWebsite:
    if website.status == WebsiteStatus.VERIFIED:
        raise WebsiteError(
            409, "website_already_verified", f"{website.domain} is already verified."
        )
    website.token = _new_token()
    website.token_expires_at = datetime.now(UTC) + TOKEN_LIFETIME
    website.last_check_result = None
    await session.commit()
    await session.refresh(website)
    return website


class CheckResult:
    VERIFIED = "verified"
    NOT_FOUND = "not_found"
    UNAVAILABLE = "unavailable"


async def verify_website(session: AsyncSession, website: ConnectedWebsite) -> ConnectedWebsite:
    """Look for the website's token in its domain's TXT records (FR-106, SW-007).

    Only a found record verifies; a missing record and a failed lookup leave it pending.
    """
    if website.status == WebsiteStatus.VERIFIED:
        return website
    now = datetime.now(UTC)
    if _aware(website.token_expires_at) <= now:
        raise WebsiteError(
            409,
            "token_expired",
            "This TXT token has expired. Get a new token and publish it instead.",
        )
    last = _aware(website.last_checked_at)
    if last is not None and now - last < CHECK_COOLDOWN:
        wait = int((CHECK_COOLDOWN - (now - last)).total_seconds()) + 1
        raise WebsiteError(
            429, "check_too_soon", f"Wait {wait} seconds before checking {website.domain} again."
        )
    website.last_checked_at = now
    try:
        values = await dns.txt_values(website.domain)
    except dns.DnsUnavailable:
        website.last_check_result = CheckResult.UNAVAILABLE
        await session.commit()
        raise WebsiteError(
            503,
            "dns_unavailable",
            f"DNS for {website.domain} did not answer. Nothing changed; try again in a minute.",
        ) from None
    expected = TXT_PREFIX + website.token
    if any(value.strip() == expected for value in values):
        website.status = WebsiteStatus.VERIFIED
        website.verified_at = now
        website.last_check_result = CheckResult.VERIFIED
    else:
        website.last_check_result = CheckResult.NOT_FOUND
    await session.commit()
    await session.refresh(website)
    return website
