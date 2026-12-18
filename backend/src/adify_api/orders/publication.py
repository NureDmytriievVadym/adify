"""FR-127 (ADY-059): the publication URL a provider enters when submitting work for review.

The URL is checked in two ways, and neither can block the review:

* **Reachability** (``probe``): Adify fetches the URL and expects a success status. The URL
  is chosen by a user, so the fetch is built not to be turned against Adify's own network
  (server-side request forgery): only http and https on their default ports, every address
  the name resolves to must be public, the connection goes to the address that was checked
  (not to a second lookup), and every redirect is checked again from the start.
* **Domain match**: the URL's host must be a verified website of the provider, or a
  subdomain of one (SRS Section 3.2.7, ADY-042). Connected social accounts (ADY-040) are
  not part of the product yet, so only websites are compared.
"""

import asyncio
import ipaddress
import re
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, field_validator
from pydantic_core import PydanticCustomError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.orders.models import Order
from adify_api.orders.publication_models import OrderPublication
from adify_api.websites.models import ConnectedWebsite, WebsiteStatus

MAX_LENGTH = 2048
# Whitespace and control characters never belong in a link; browsers would silently drop them.
FORBIDDEN = re.compile(r"[\s\x00-\x1f\x7f]")
DEFAULT_PORTS = {"http": 80, "https": 443}
MAX_REDIRECTS = 5
# One page load and its redirects must finish within this time, so a slow site cannot stall
# the provider's submission.
CHECK_TIMEOUT_SECONDS = 8.0
USER_AGENT = "Adify-publication-check/1.0"

MATCHED = "matched"
MISMATCH = "mismatch"
NO_VERIFIED_WEBSITES = "no_verified_websites"

# What each failure means for the customer; the codes are stored, the sentences are shown.
FAILURE_MESSAGES = {
    "dns": "The link’s address could not be found.",
    "blocked": "The link points to an address Adify does not check.",
    "timeout": "The page did not answer in time.",
    "unreachable": "The page could not be reached.",
    "bad_status": "The page answered with an error.",
    "too_many_redirects": "The link redirects too many times.",
    "check_failed": "Adify could not check this link.",
}
DOMAIN_MESSAGES = {
    MISMATCH: "The link is not on a website the provider has verified in Adify.",
    NO_VERIFIED_WEBSITES: "The provider has not verified any website in Adify to compare it with.",
}

Resolver = Callable[[str], Awaitable[list[str]]]


def check_publication_url(value: str) -> str:
    """Return the URL if it can be checked, else raise a 422-style error."""
    if len(value) > MAX_LENGTH:
        raise PydanticCustomError(
            "publication_url_too_long", "The link can be at most 2,048 characters long."
        )
    parts = urlsplit(value)
    try:
        port = parts.port
    except ValueError:
        port = -1
    scheme = parts.scheme.lower()
    # Credentials in a link (https://user:pass@host) would be shown to the customer.
    if (
        scheme not in DEFAULT_PORTS
        or FORBIDDEN.search(value)
        or not parts.hostname
        or port == -1
        or "@" in parts.netloc
    ):
        raise PydanticCustomError(
            "publication_url_invalid",
            "Enter the link where the ad was published, for example https://example.com/page.",
        )
    if port not in (None, DEFAULT_PORTS[scheme]):
        raise PydanticCustomError(
            "publication_url_port", "Use a link without a custom port number."
        )
    return value


class ReviewSubmission(BaseModel):
    """The optional body of "submit for review": the link where the ad was published."""

    model_config = ConfigDict(extra="forbid")

    publication_url: str | None = None

    @field_validator("publication_url")
    @classmethod
    def acceptable(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return check_publication_url(value) if value else None


@dataclass(frozen=True)
class Probe:
    reachable: bool
    status_code: int | None = None
    failure: str | None = None


@dataclass(frozen=True)
class Check:
    probe: Probe
    domain_result: str
    matched_domain: str | None


def is_public(address: str) -> bool:
    """Whether the address is on the public internet. Private, loopback, link-local, shared
    (100.64.0.0/10), reserved, multicast and unspecified addresses are not."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


async def system_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(
        host, None, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP
    )
    return list(dict.fromkeys(info[4][0] for info in infos))


def _pinned(url: str, address: str) -> str:
    """The URL with its host replaced by the address that was checked."""
    parts = urlsplit(url)
    host = f"[{address}]" if ":" in address else address
    return parts._replace(netloc=host).geturl()


async def _fetch_once(
    client: httpx.AsyncClient, url: str, host: str, address: str
) -> httpx.Response:
    request = client.build_request(
        "GET",
        _pinned(url, address),
        headers={"Host": host, "User-Agent": USER_AGENT, "Accept": "text/html,*/*;q=0.8"},
        # TLS names and checks the certificate for the real host, not for the address.
        extensions={"sni_hostname": host},
    )
    response = await client.send(request, stream=True)
    # Only the status line and headers matter: the page itself is never read.
    await response.aclose()
    return response


async def probe(
    url: str,
    *,
    resolve: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Probe:
    """Whether the URL answers with a success status, following up to five redirects."""
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            return await _probe(url, resolve, transport)
    except TimeoutError:
        return Probe(False, failure="timeout")


async def _probe(url: str, resolve: Resolver, transport: httpx.AsyncBaseTransport | None) -> Probe:
    async with httpx.AsyncClient(transport=transport, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            scheme, host = parts.scheme.lower(), (parts.hostname or "").lower()
            try:
                port = parts.port
            except ValueError:
                return Probe(False, failure="blocked")
            # A redirect may lead anywhere, so every hop meets the same rules as the first.
            if scheme not in DEFAULT_PORTS or not host or port not in (None, DEFAULT_PORTS[scheme]):
                return Probe(False, failure="blocked")
            try:
                ipaddress.ip_address(host)
                addresses = [host]
            except ValueError:
                try:
                    addresses = await resolve(host)
                except OSError:
                    return Probe(False, failure="dns")
            if not addresses:
                return Probe(False, failure="dns")
            if not all(is_public(address) for address in addresses):
                return Probe(False, failure="blocked")
            try:
                response = await _fetch_once(client, url, host, addresses[0])
            except httpx.TimeoutException:
                return Probe(False, failure="timeout")
            except httpx.HTTPError:
                return Probe(False, failure="unreachable")
            if response.is_redirect and (location := response.headers.get("location")):
                url = urljoin(url, location)
                continue
            if 200 <= response.status_code < 300:
                return Probe(True, response.status_code)
            return Probe(False, response.status_code, "bad_status")
    return Probe(False, failure="too_many_redirects")


def match_domain(host: str, verified: list[str]) -> str | None:
    """The verified domain the host is, or is a subdomain of; the most specific one wins."""
    host = host.lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    hits = [domain for domain in verified if host == domain or host.endswith(f".{domain}")]
    return max(hits, key=len, default=None)


async def verified_domains(session: AsyncSession, account_id) -> list[str]:
    return list(
        await session.scalars(
            select(ConnectedWebsite.domain).where(
                ConnectedWebsite.account_id == account_id,
                ConnectedWebsite.status == WebsiteStatus.VERIFIED,
            )
        )
    )


async def check(
    session: AsyncSession,
    order: Order,
    url: str,
    *,
    resolve: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Check:
    """Both checks of the URL. It never raises: a check that fails to run is recorded as such,
    because the review goes ahead either way (FR-127)."""
    try:
        result = await probe(url, resolve=resolve, transport=transport)
    except Exception:  # noqa: BLE001 - the review must not depend on the check
        result = Probe(False, failure="check_failed")
    domains = await verified_domains(session, order.provider_id)
    matched = match_domain(urlsplit(url).hostname or "", domains)
    if matched:
        domain_result = MATCHED
    else:
        domain_result = MISMATCH if domains else NO_VERIFIED_WEBSITES
    return Check(result, domain_result, matched)


async def find_publication(session: AsyncSession, order: Order) -> OrderPublication | None:
    return await session.scalar(
        select(OrderPublication).where(OrderPublication.order_id == order.id)
    )


async def save(session: AsyncSession, order: Order, url: str, result: Check) -> OrderPublication:
    """Record the URL and its check, replacing what an earlier submission left."""
    record = await find_publication(session, order) or OrderPublication(order_id=order.id)
    now = datetime.now(UTC)
    record.url = url
    record.submitted_at = now
    record.checked_at = now
    record.reachable = None if result.probe.failure == "check_failed" else result.probe.reachable
    record.status_code = result.probe.status_code
    record.failure = result.probe.failure
    record.domain_result = result.domain_result
    record.matched_domain = result.matched_domain
    session.add(record)
    return record


def warnings(record: OrderPublication) -> list[dict[str, str]]:
    """What the customer should look at: a problem with the page and a domain that does not
    match. An empty list means both checks passed."""
    found = []
    if record.failure:
        found.append({"code": record.failure, "message": FAILURE_MESSAGES[record.failure]})
    if record.domain_result != MATCHED:
        found.append(
            {
                "code": f"domain_{record.domain_result}",
                "message": DOMAIN_MESSAGES[record.domain_result],
            }
        )
    return found
