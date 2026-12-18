"""ADY-059 (FR-127): the URL where the ad was published, checked when work is submitted."""

import socket
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from httpx import AsyncClient
from pydantic import ValidationError
from test_orders import sign_up
from test_payments import FakeMono
from test_start_work import create_order, get_order, pay

from adify_api.core.config import get_settings
from adify_api.orders import publication
from adify_api.orders.publication import Probe, ReviewSubmission, is_public, match_domain
from adify_api.payments.mono import get_mono
from adify_api.websites.models import ConnectedWebsite, WebsiteStatus

pytestmark = pytest.mark.anyio

PAGE = "https://blog.example.com/posts/summer-sale"


@pytest.fixture(autouse=True)
def no_mono_settings(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "mono_token", "")
    monkeypatch.setattr(settings, "api_public_url", "")


@pytest.fixture
def mono(app) -> FakeMono:
    fake = FakeMono()
    app.dependency_overrides[get_mono] = lambda: fake
    return fake


@pytest.fixture
async def customer(client, sessionmaker):
    return await sign_up(client, sessionmaker, "customer", "customer@example.com", "+380671111111")


@pytest.fixture
async def provider(client, sessionmaker):
    return await sign_up(client, sessionmaker, "provider", "provider@example.com", "+380672222222")


@pytest.fixture
async def started(client, mono, customer, provider) -> str:
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    return order


class Fetches:
    """Stands in for the network: records the URLs that would be fetched."""

    def __init__(self) -> None:
        self.urls: list[str] = []
        self.result = Probe(True, 200)
        self.error: Exception | None = None


@pytest.fixture
def fetches(monkeypatch) -> Fetches:
    fake = Fetches()

    async def probe(url: str, **_):
        fake.urls.append(url)
        if fake.error:
            raise fake.error
        return fake.result

    monkeypatch.setattr(publication, "probe", probe)
    return fake


async def verify_website(sessionmaker, client, order: str, headers, domain: str, *, verified=True):
    provider_id = uuid.UUID((await get_order(client, order, headers))["provider"]["id"])
    async with sessionmaker() as session:
        session.add(
            ConnectedWebsite(
                account_id=provider_id,
                domain=domain,
                token=uuid.uuid4().hex,
                token_expires_at=datetime.now(UTC) + timedelta(days=7),
                status=WebsiteStatus.VERIFIED if verified else WebsiteStatus.PENDING,
            )
        )
        await session.commit()


async def submit(client: AsyncClient, order: str, provider, url: str | None = PAGE, **extra):
    body = {"publication_url": url, **extra} if url is not None else None
    return await client.post(f"/api/v1/orders/{order}/review", json=body, headers=provider)


async def read(client: AsyncClient, order: str, headers):
    return await client.get(f"/api/v1/orders/{order}/publication", headers=headers)


# --- submitting with a URL ---------------------------------------------------------------


async def test_a_reachable_url_on_a_verified_website_has_no_warnings(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")

    response = await submit(client, started, provider)
    seen = await read(client, started, customer)

    assert response.status_code == 200
    assert response.json()["status"] == "in_review"
    assert fetches.urls == [PAGE]
    assert seen.status_code == 200
    body = seen.json()
    assert body["url"] == PAGE
    assert body["reachable"] is True
    assert body["status_code"] == 200
    assert body["domain_result"] == "matched"
    assert body["matched_domain"] == "example.com"
    assert body["warnings"] == []
    assert body["checked_at"] and body["submitted_at"]


async def test_the_provider_reads_the_same_result(client, sessionmaker, provider, started, fetches):
    await verify_website(sessionmaker, client, started, provider, "blog.example.com")
    await submit(client, started, provider)

    seen = await read(client, started, provider)

    assert seen.status_code == 200
    assert seen.json()["matched_domain"] == "blog.example.com"


async def test_a_domain_that_does_not_match_is_a_warning_and_review_goes_on(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "other-site.com")

    response = await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert response.status_code == 200
    assert response.json()["status"] == "in_review"
    assert body["domain_result"] == "mismatch"
    assert body["matched_domain"] is None
    assert [w["code"] for w in body["warnings"]] == ["domain_mismatch"]
    assert "verified" in body["warnings"][0]["message"]


async def test_no_verified_website_at_all_is_its_own_warning(
    client, sessionmaker, customer, provider, started, fetches
):
    # A website that is only pending (the DNS record was never found) does not count.
    await verify_website(sessionmaker, client, started, provider, "example.com", verified=False)

    await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert body["domain_result"] == "no_verified_websites"
    assert [w["code"] for w in body["warnings"]] == ["domain_no_verified_websites"]


async def test_an_unreachable_page_is_a_warning_and_review_goes_on(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    fetches.result = Probe(False, 404, "bad_status")

    response = await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert response.json()["status"] == "in_review"
    assert body["reachable"] is False
    assert body["status_code"] == 404
    assert [w["code"] for w in body["warnings"]] == ["bad_status"]


async def test_both_problems_are_reported_together(client, customer, provider, started, fetches):
    fetches.result = Probe(False, failure="timeout")

    await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert [w["code"] for w in body["warnings"]] == ["timeout", "domain_no_verified_websites"]


async def test_a_check_that_crashes_is_recorded_and_never_blocks_the_review(
    client, customer, provider, started, fetches
):
    fetches.error = RuntimeError("boom")

    response = await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert response.status_code == 200
    assert response.json()["status"] == "in_review"
    assert body["reachable"] is None
    assert body["warnings"][0]["code"] == "check_failed"


async def test_a_subdomain_of_a_verified_website_matches(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")

    await submit(client, started, provider, "http://News.Example.com/a")

    assert (await read(client, started, customer)).json()["domain_result"] == "matched"


# --- the URL itself ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "kind"),
    [
        ("ftp://example.com/a", "publication_url_invalid"),
        ("javascript:alert(1)", "publication_url_invalid"),
        ("example.com/page", "publication_url_invalid"),
        ("https://user:pass@example.com/", "publication_url_invalid"),
        ("https://exa mple.com/", "publication_url_invalid"),
        ("https:///page", "publication_url_invalid"),
        ("https://example.com:8443/", "publication_url_port"),
        ("https://example.com/" + "a" * 2048, "publication_url_too_long"),
    ],
)
async def test_an_unusable_url_is_refused_and_the_order_stays_in_progress(
    client, customer, provider, started, fetches, url, kind
):
    response = await submit(client, started, provider, url)

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == kind
    assert (await get_order(client, started, customer))["status"] == "in_progress"
    assert fetches.urls == []
    assert (await read(client, started, customer)).status_code == 404


async def test_the_url_is_trimmed_and_the_standard_port_is_allowed(
    client, customer, provider, started, fetches
):
    response = await submit(client, started, provider, "  https://example.com:443/a  ")

    assert response.status_code == 200
    assert (await read(client, started, customer)).json()["url"] == "https://example.com:443/a"


@pytest.mark.parametrize("body", [None, {}, {"publication_url": None}, {"publication_url": "  "}])
async def test_the_url_is_optional(client, customer, provider, started, fetches, body):
    response = await client.post(f"/api/v1/orders/{started}/review", json=body, headers=provider)

    assert response.status_code == 200
    assert response.json()["status"] == "in_review"
    assert fetches.urls == []
    assert (await read(client, started, customer)).status_code == 404


async def test_extra_fields_are_refused(client, provider, started, fetches):
    response = await submit(client, started, provider, PAGE, note="x")

    assert response.status_code == 422
    assert fetches.urls == []


# --- who may submit, and when --------------------------------------------------------------


async def test_the_customer_cannot_submit_and_nothing_is_fetched(
    client, customer, started, fetches
):
    response = await submit(client, started, customer)

    assert response.status_code == 403
    assert fetches.urls == []


async def test_an_order_that_is_not_in_progress_is_refused_before_any_fetch(
    client, customer, provider, mono, fetches
):
    order = await create_order(client, customer, provider)  # still awaiting payment

    response = await submit(client, order, provider)

    assert response.status_code == 409
    assert fetches.urls == []


async def test_submitting_again_after_changes_replaces_the_result(
    client, sessionmaker, customer, provider, started, fetches
):
    await submit(client, started, provider, "https://one.example.net/a")
    change = (
        await client.post(
            f"/api/v1/orders/{started}/change-requests",
            json={"message": "Move it higher."},
            headers=customer,
        )
    ).json()["change_requests"][0]
    await client.post(
        f"/api/v1/orders/{started}/change-requests/{change['id']}/agree", headers=provider
    )
    fetches.result = Probe(False, 500, "bad_status")

    await submit(client, started, provider, "https://two.example.net/b")
    body = (await read(client, started, customer)).json()

    assert fetches.urls == ["https://one.example.net/a", "https://two.example.net/b"]
    assert body["url"] == "https://two.example.net/b"
    assert body["status_code"] == 500


async def test_a_stranger_cannot_read_the_result(client, sessionmaker, provider, started, fetches):
    await submit(client, started, provider)
    stranger = await sign_up(
        client, sessionmaker, "customer", "stranger@example.com", "+380673333333"
    )

    assert (await read(client, started, stranger)).status_code == 403
    assert (await client.get(f"/api/v1/orders/{started}/publication")).status_code == 401


async def test_the_result_is_missing_until_a_url_is_submitted(
    client, customer, provider, started, fetches
):
    seen = await read(client, started, customer)

    assert seen.status_code == 404
    assert seen.json()["detail"][0]["type"] == "publication_not_found"


# --- the checks themselves -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.216.34", True),
        ("2606:2800:220:1:248:1893:25c8:1946", True),
        ("127.0.0.1", False),
        ("10.0.0.5", False),
        ("172.16.0.1", False),
        ("192.168.1.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),
        ("224.0.0.1", False),
        ("::1", False),
        ("fe80::1", False),
        ("fc00::1", False),
        ("::ffff:127.0.0.1", False),
        ("::ffff:10.0.0.1", False),
        ("not-an-address", False),
    ],
)
def test_only_public_addresses_are_fetched(address, public):
    assert is_public(address) is public


@pytest.mark.parametrize(
    ("host", "verified", "expected"),
    [
        ("example.com", ["example.com"], "example.com"),
        ("blog.example.com", ["example.com"], "example.com"),
        ("a.b.example.com", ["example.com"], "example.com"),
        ("EXAMPLE.com.", ["example.com"], "example.com"),
        ("blog.example.com", ["example.com", "blog.example.com"], "blog.example.com"),
        ("evilexample.com", ["example.com"], None),
        ("example.com.evil.net", ["example.com"], None),
        ("example.org", ["example.com"], None),
        ("example.com", [], None),
        ("пример.укр", ["xn--e1afmkfd.xn--j1amh"], "xn--e1afmkfd.xn--j1amh"),
    ],
)
def test_a_host_matches_a_verified_domain_or_its_subdomain_only(host, verified, expected):
    assert match_domain(host, verified) == expected


def test_the_submission_body_validates_the_url():
    assert ReviewSubmission(publication_url=" https://example.com/a ").publication_url == (
        "https://example.com/a"
    )
    assert ReviewSubmission(publication_url="").publication_url is None
    with pytest.raises(ValidationError):
        ReviewSubmission(publication_url="http://example.com:81/")


class Net:
    """A fake network: a resolver table and a transport that answers from a script."""

    def __init__(self, hosts: dict[str, list[str]], pages: dict[str, httpx.Response] | None = None):
        self.hosts = hosts
        self.pages = pages or {}
        self.requests: list[httpx.Request] = []

    async def resolve(self, host: str) -> list[str]:
        if host not in self.hosts:
            raise socket.gaierror("not found")
        return self.hosts[host]

    @property
    def transport(self) -> httpx.MockTransport:
        def handle(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            page = self.pages.get(request.headers["host"] + request.url.path)
            if page is None:
                return httpx.Response(200)
            return page

        return httpx.MockTransport(handle)

    async def probe(self, url: str) -> Probe:
        return await publication.probe(url, resolve=self.resolve, transport=self.transport)


def redirect(to: str, code: int = 302) -> httpx.Response:
    return httpx.Response(code, headers={"location": to})


async def test_a_page_that_answers_is_reachable_and_is_fetched_at_the_checked_address():
    net = Net({"blog.example.com": ["93.184.216.34"]})

    result = await net.probe(PAGE)

    assert result == Probe(True, 200)
    [request] = net.requests
    assert request.method == "GET"
    # The connection goes to the address that was checked, not to a second lookup of the name.
    assert request.url.host == "93.184.216.34"
    assert request.headers["host"] == "blog.example.com"
    assert request.url.path == "/posts/summer-sale"
    assert request.extensions["sni_hostname"] == "blog.example.com"
    assert "Adify" in request.headers["user-agent"]


async def test_an_ipv6_address_is_pinned_in_brackets():
    net = Net({"blog.example.com": ["2606:2800:220:1:248:1893:25c8:1946"]})

    assert (await net.probe(PAGE)).reachable is True
    assert net.requests[0].url.host == "2606:2800:220:1:248:1893:25c8:1946"


@pytest.mark.parametrize(
    "addresses",
    [
        ["127.0.0.1"],
        ["10.1.2.3"],
        ["192.168.0.10"],
        ["169.254.169.254"],  # cloud metadata
        ["100.64.0.1"],
        ["::1"],
        ["::ffff:127.0.0.1"],
        ["93.184.216.34", "10.0.0.1"],  # one private answer is enough to refuse
    ],
)
async def test_a_name_that_resolves_to_a_private_address_is_not_fetched(addresses):
    net = Net({"blog.example.com": addresses})

    result = await net.probe(PAGE)

    assert result == Probe(False, failure="blocked")
    assert net.requests == []


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://0x7f000001/",
        "http://2130706433/",
        "http://localhost:80/",
        "https://example.com:8443/",
        "ftp://example.com/",
    ],
)
async def test_a_link_to_an_internal_address_is_not_fetched(url):
    # Numeric hosts are written in several ways; a name like localhost resolves to loopback.
    net = Net(
        {"localhost": ["127.0.0.1"], "0x7f000001": ["127.0.0.1"], "2130706433": ["127.0.0.1"]}
    )

    result = await net.probe(url)

    assert result.reachable is False
    assert result.failure == "blocked"
    assert net.requests == []


async def test_a_redirect_to_a_private_address_is_stopped():
    net = Net(
        {"blog.example.com": ["93.184.216.34"], "internal.example.com": ["10.0.0.7"]},
        {"blog.example.com/posts/summer-sale": redirect("http://internal.example.com/admin")},
    )

    result = await net.probe(PAGE)

    assert result == Probe(False, failure="blocked")
    assert len(net.requests) == 1  # only the first hop was fetched


async def test_a_redirect_to_a_metadata_address_or_another_port_is_stopped():
    for target in ("http://169.254.169.254/", "https://blog.example.com:9000/", "ftp://x.com/"):
        net = Net(
            {"blog.example.com": ["93.184.216.34"]},
            {"blog.example.com/posts/summer-sale": redirect(target)},
        )

        assert (await net.probe(PAGE)).failure == "blocked"
        assert len(net.requests) == 1


async def test_redirects_are_followed_and_relative_ones_resolved():
    net = Net(
        {"blog.example.com": ["93.184.216.34"], "www.example.org": ["93.184.216.35"]},
        {
            "blog.example.com/posts/summer-sale": redirect("https://www.example.org/moved", 301),
            "www.example.org/moved": redirect("/final", 307),
            "www.example.org/final": httpx.Response(200),
        },
    )

    result = await net.probe(PAGE)

    assert result == Probe(True, 200)
    assert [r.url.host for r in net.requests] == ["93.184.216.34"] + ["93.184.216.35"] * 2
    assert [r.headers["host"] for r in net.requests] == [
        "blog.example.com",
        "www.example.org",
        "www.example.org",
    ]


async def test_a_redirect_loop_gives_up():
    net = Net(
        {"blog.example.com": ["93.184.216.34"]},
        {"blog.example.com/posts/summer-sale": redirect(PAGE)},
    )

    result = await net.probe(PAGE)

    assert result == Probe(False, failure="too_many_redirects")
    assert len(net.requests) == publication.MAX_REDIRECTS + 1


@pytest.mark.parametrize("code", [301 + 100, 403, 404, 410, 500, 503])
async def test_an_error_status_is_not_reachable(code):
    net = Net(
        {"blog.example.com": ["93.184.216.34"]},
        {"blog.example.com/posts/summer-sale": httpx.Response(code)},
    )

    assert await net.probe(PAGE) == Probe(False, code, "bad_status")


@pytest.mark.parametrize("code", [200, 201, 204, 206])
async def test_any_success_status_is_reachable(code):
    net = Net(
        {"blog.example.com": ["93.184.216.34"]},
        {"blog.example.com/posts/summer-sale": httpx.Response(code)},
    )

    assert await net.probe(PAGE) == Probe(True, code)


async def test_a_redirect_without_a_location_is_an_error_status():
    net = Net(
        {"blog.example.com": ["93.184.216.34"]},
        {"blog.example.com/posts/summer-sale": httpx.Response(302)},
    )

    assert await net.probe(PAGE) == Probe(False, 302, "bad_status")


async def test_a_name_that_does_not_exist_is_a_dns_failure():
    assert await Net({}).probe(PAGE) == Probe(False, failure="dns")
    assert await Net({"blog.example.com": []}).probe(PAGE) == Probe(False, failure="dns")


@pytest.mark.parametrize(
    ("error", "failure"),
    [
        (httpx.ConnectTimeout("slow"), "timeout"),
        (httpx.ReadTimeout("slow"), "timeout"),
        (httpx.ConnectError("refused"), "unreachable"),
        (httpx.RemoteProtocolError("bad"), "unreachable"),
    ],
)
async def test_network_errors_are_classified(error, failure):
    def handle(request):
        raise error

    result = await publication.probe(
        PAGE,
        resolve=Net({"blog.example.com": ["93.184.216.34"]}).resolve,
        transport=httpx.MockTransport(handle),
    )

    assert result == Probe(False, failure=failure)


async def test_a_slow_lookup_cannot_hold_the_check_for_long(monkeypatch):
    import asyncio

    async def slow(host: str) -> list[str]:
        await asyncio.sleep(5)
        return ["93.184.216.34"]

    monkeypatch.setattr(publication, "CHECK_TIMEOUT_SECONDS", 0.05)

    assert await publication.probe(PAGE, resolve=slow) == Probe(False, failure="timeout")


# --- removed websites (ADY-043, FR-108) ----------------------------------------------------


async def website_id(client, provider, domain: str) -> str:
    sites = (await client.get("/api/v1/accounts/me/websites", headers=provider)).json()
    return next(site["id"] for site in sites if site["domain"] == domain)


async def test_a_removed_website_no_longer_matches_a_publication_url(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    site = await website_id(client, provider, "example.com")

    removed = await client.delete(f"/api/v1/accounts/me/websites/{site}", headers=provider)
    await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert removed.status_code == 204
    assert body["domain_result"] == "no_verified_websites"
    assert body["matched_domain"] is None
    assert [w["code"] for w in body["warnings"]] == ["domain_no_verified_websites"]


async def test_removing_one_website_keeps_the_others_matching(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    await verify_website(sessionmaker, client, started, provider, "other-site.com")
    site = await website_id(client, provider, "other-site.com")

    await client.delete(f"/api/v1/accounts/me/websites/{site}", headers=provider)
    await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert body["domain_result"] == "matched"
    assert body["matched_domain"] == "example.com"


async def test_a_removed_parent_domain_leaves_a_more_specific_website_matching(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    await verify_website(sessionmaker, client, started, provider, "blog.example.com")
    site = await website_id(client, provider, "example.com")

    await client.delete(f"/api/v1/accounts/me/websites/{site}", headers=provider)
    await submit(client, started, provider)

    assert (await read(client, started, customer)).json()["matched_domain"] == "blog.example.com"


async def test_a_result_stored_before_the_removal_is_not_rewritten(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    await submit(client, started, provider)
    site = await website_id(client, provider, "example.com")

    await client.delete(f"/api/v1/accounts/me/websites/{site}", headers=provider)
    body = (await read(client, started, customer)).json()

    # It records what was checked when the provider submitted the work.
    assert body["domain_result"] == "matched"
    assert body["warnings"] == []


async def test_a_removed_website_added_again_must_be_verified_again(
    client, sessionmaker, customer, provider, started, fetches
):
    await verify_website(sessionmaker, client, started, provider, "example.com")
    site = await website_id(client, provider, "example.com")
    await client.delete(f"/api/v1/accounts/me/websites/{site}", headers=provider)

    added = await client.post(
        "/api/v1/accounts/me/websites", json={"domain": "example.com"}, headers=provider
    )
    await submit(client, started, provider)
    body = (await read(client, started, customer)).json()

    assert added.json()["status"] == "pending"
    assert body["domain_result"] == "no_verified_websites"
