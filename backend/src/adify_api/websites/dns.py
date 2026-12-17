"""DNS TXT lookups for website verification (SW-007)."""

import asyncio

import dns.asyncresolver
import dns.exception
import dns.resolver

from adify_api.core.config import get_settings

# RFC 2606 reserves these top-level names, so no real domain can be routed to the test zone.
TEST_SUFFIXES = (".example", ".test")


class DnsUnavailable(Exception):
    """The lookup could not be answered, which says nothing about the record."""


def is_test_domain(domain: str) -> bool:
    return domain.endswith(TEST_SUFFIXES)


async def _resolver(domain: str) -> dns.asyncresolver.Resolver:
    settings = get_settings()
    test_server = settings.dns_test_nameserver
    if test_server and is_test_domain(domain):
        host, _, port = test_server.rpartition(":") if ":" in test_server else (test_server, "", "")
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, None)
        except OSError as error:
            raise DnsUnavailable(f"test nameserver {host}: {error}") from None
        resolver = dns.asyncresolver.Resolver(configure=False)
        resolver.nameservers = [infos[0][4][0]]
        resolver.port = int(port or 53)
    else:
        resolver = dns.asyncresolver.Resolver()
    # Each server gets a few tries within the overall limit before the check gives up.
    resolver.lifetime = settings.dns_timeout_seconds
    resolver.timeout = settings.dns_timeout_seconds / 3
    return resolver


async def txt_values(domain: str) -> list[str]:
    """Every TXT record on the domain itself, each with its strings joined (RFC 7208 3.3)."""
    resolver = await _resolver(domain)
    try:
        answer = await resolver.resolve(domain, "TXT", raise_on_no_answer=False)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException as error:
        raise DnsUnavailable(str(error) or type(error).__name__) from None
    if answer.rrset is None:
        return []
    return [b"".join(record.strings).decode("utf-8", "replace") for record in answer.rrset]
