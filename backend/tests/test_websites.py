import uuid
from datetime import UTC, datetime, timedelta

import dns.asyncresolver
import dns.message
import dns.rcode
import dns.resolver
import dns.rrset
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import update
from test_orders import sign_up

from adify_api.accounts.models import Account, AccountRole
from adify_api.core.config import get_settings
from adify_api.dev import dns_zone
from adify_api.websites import dns as website_dns
from adify_api.websites.models import ConnectedWebsite
from adify_api.websites.service import WebsiteError, normalize_domain

pytestmark = pytest.mark.anyio

WEBSITES = "/api/v1/accounts/me/websites"


@pytest.fixture
async def owner(client, sessionmaker):
    return await sign_up(
        client, sessionmaker, "provider", "site.owner@example.com", "+380673000001"
    )


@pytest.fixture
async def stranger(client, sessionmaker):
    return await sign_up(
        client, sessionmaker, "customer", "site.stranger@example.com", "+380673000002"
    )


@pytest.mark.parametrize(
    ("typed", "domain"),
    [
        ("test.example", "test.example"),
        ("  Test.Example.  ", "test.example"),
        ("https://www.Example.com/about?x=1", "www.example.com"),
        ("shop.example.com:8080", "shop.example.com"),
        ("пример.укр", "xn--e1afmkfd.xn--j1amh"),
    ],
)
def test_a_typed_domain_or_address_becomes_its_host_name(typed, domain):
    assert normalize_domain(typed) == domain


@pytest.mark.parametrize(
    "typed", ["", "localhost", "192.168.0.1", "https://[::1]/", "exa mple.com", "-bad.com", "a.123"]
)
def test_what_is_not_a_domain_is_refused(typed):
    with pytest.raises(WebsiteError) as error:
        normalize_domain(typed)
    assert error.value.type == "invalid_domain"


async def test_adding_a_domain_issues_a_txt_token(client, owner):
    response = await client.post(WEBSITES, headers=owner, json={"domain": "https://Test.example/"})
    assert response.status_code == 201
    site = response.json()
    assert site["domain"] == "test.example"
    assert site["status"] == "pending"
    assert site["txt_record_name"] == "test.example"
    token = site["txt_record_value"].removeprefix("adify-site-verification=")
    assert len(token) == 32 and token != site["txt_record_value"]
    expires = datetime.fromisoformat(site["token_expires_at"])
    assert timedelta(days=6, hours=23) < expires - datetime.now(UTC) <= timedelta(days=7)
    assert site["token_expired"] is False

    listed = await client.get(WEBSITES, headers=owner)
    assert [item["id"] for item in listed.json()] == [site["id"]]


async def test_each_domain_once_per_user_with_its_own_token(client, owner, stranger):
    first = await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})
    again = await client.post(WEBSITES, headers=owner, json={"domain": "TEST.example."})
    assert again.status_code == 409
    assert again.json()["detail"][0]["type"] == "website_already_added"

    # Someone else may claim the same domain; only the one who publishes their token verifies.
    other = await client.post(WEBSITES, headers=stranger, json={"domain": "test.example"})
    assert other.status_code == 201
    assert other.json()["txt_record_value"] != first.json()["txt_record_value"]


async def test_an_invalid_domain_is_explained(client, owner):
    response = await client.post(WEBSITES, headers=owner, json={"domain": "10.0.0.1"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"] == "Enter a domain name, not an IP address."


async def test_websites_are_private_to_their_owner(client, owner, stranger):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    assert (await client.get(WEBSITES, headers=stranger)).json() == []
    reissue = await client.post(f"{WEBSITES}/{site['id']}/token", headers=stranger)
    assert reissue.status_code == 404
    assert (await client.get(WEBSITES)).status_code == 401


async def test_an_expired_token_is_replaced_on_request(client, sessionmaker, owner):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    async with sessionmaker() as session:
        stored = await session.get(ConnectedWebsite, uuid.UUID(site["id"]))
        stored.token_expires_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()

    listed = (await client.get(WEBSITES, headers=owner)).json()[0]
    assert listed["token_expired"] is True

    fresh = await client.post(f"{WEBSITES}/{site['id']}/token", headers=owner)
    assert fresh.status_code == 200
    assert fresh.json()["token_expired"] is False
    assert fresh.json()["txt_record_value"] != site["txt_record_value"]


async def test_staff_accounts_cannot_connect_websites(client, sessionmaker, owner):
    async with sessionmaker() as session:
        await session.execute(
            update(Account)
            .where(Account.email == "site.owner@example.com")
            .values(role=AccountRole.MODERATOR)
        )
        await session.commit()
    response = await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})
    assert response.status_code == 403


@pytest.fixture
def zone(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    """TXT records by domain, answered instead of real DNS; a missing domain is NXDOMAIN."""
    records: dict[str, list[str]] = {}

    async def txt_values(domain: str) -> list[str]:
        if domain in records.get("__down__", []):
            raise website_dns.DnsUnavailable("timed out")
        return list(records.get(domain, []))

    monkeypatch.setattr(website_dns, "txt_values", txt_values)
    return records


async def allow_next_check(sessionmaker, site_id: str) -> None:
    async with sessionmaker() as session:
        stored = await session.get(ConnectedWebsite, uuid.UUID(site_id))
        stored.last_checked_at = datetime.now(UTC) - timedelta(minutes=1)
        await session.commit()


async def test_verify_before_publishing_finds_no_record(client, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    zone["test.example"] = ["v=spf1 -all"]
    response = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert response.status_code == 200
    checked = response.json()
    assert checked["status"] == "pending"
    assert checked["last_check_result"] == "not_found"
    assert checked["verified_at"] is None
    assert checked["last_checked_at"] is not None


async def test_the_published_token_verifies_the_domain(client, sessionmaker, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    await allow_next_check(sessionmaker, site["id"])

    zone["test.example"] = ["v=spf1 -all", f"  {site['txt_record_value']} "]
    response = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    verified = response.json()
    assert verified["status"] == "verified"
    assert verified["last_check_result"] == "verified"
    assert verified["verified_at"] is not None

    # Verified stays verified: no new lookup, no token replacement.
    zone["test.example"] = []
    again = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert again.status_code == 200 and again.json()["status"] == "verified"
    reissue = await client.post(f"{WEBSITES}/{site['id']}/token", headers=owner)
    assert reissue.status_code == 409


async def test_another_users_token_does_not_verify(client, owner, stranger, zone):
    mine = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    theirs = (await client.post(WEBSITES, headers=stranger, json={"domain": "test.example"})).json()
    zone["test.example"] = [theirs["txt_record_value"]]

    response = await client.post(f"{WEBSITES}/{mine['id']}/verify", headers=owner)
    assert response.json()["status"] == "pending"
    response = await client.post(f"{WEBSITES}/{theirs['id']}/verify", headers=stranger)
    assert response.json()["status"] == "verified"


async def test_a_failed_lookup_changes_nothing(client, sessionmaker, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    zone["test.example"] = [site["txt_record_value"]]
    zone["__down__"] = ["test.example"]

    response = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert response.status_code == 503
    assert response.json()["detail"][0]["type"] == "dns_unavailable"
    listed = (await client.get(WEBSITES, headers=owner)).json()[0]
    assert listed["status"] == "pending"
    assert listed["last_check_result"] == "unavailable"

    zone["__down__"] = []
    await allow_next_check(sessionmaker, site["id"])
    retried = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert retried.json()["status"] == "verified"


async def test_repeated_clicks_wait_for_the_cooldown(client, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    response = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert response.status_code == 429
    assert response.json()["detail"][0]["msg"].startswith("Wait ")


async def test_an_expired_token_cannot_verify(client, sessionmaker, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    zone["test.example"] = [site["txt_record_value"]]
    async with sessionmaker() as session:
        stored = await session.get(ConnectedWebsite, uuid.UUID(site["id"]))
        stored.token_expires_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()
    response = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert response.status_code == 409
    assert response.json()["detail"][0]["type"] == "token_expired"


class FakeAnswer:
    def __init__(self, rrset):
        self.rrset = rrset


@pytest.fixture
def resolve(monkeypatch: pytest.MonkeyPatch):
    """Replaces the resolver's network call; returns the resolvers that were asked."""
    asked: list[dns.asyncresolver.Resolver] = []

    def install(behaviour):
        async def fake(self, name, rdtype, **kwargs):
            asked.append(self)
            return behaviour(name)

        monkeypatch.setattr(dns.asyncresolver.Resolver, "resolve", fake)
        return asked

    return install


def raising(error: type[Exception]):
    def behaviour(name):
        raise error()

    return behaviour


async def test_txt_strings_of_one_record_are_joined(resolve):
    rrset = dns.rrset.from_text(
        "test.example.", 60, "IN", "TXT", '"adify-site-" "verification=ab"', '"v=spf1 -all"'
    )
    resolve(lambda name: FakeAnswer(rrset))
    values = await website_dns.txt_values("test.example")
    assert sorted(values) == ["adify-site-verification=ab", "v=spf1 -all"]


@pytest.mark.parametrize("error", [dns.resolver.NXDOMAIN, dns.resolver.NoAnswer])
async def test_a_missing_name_or_record_is_no_record(resolve, error):
    resolve(raising(error))
    assert await website_dns.txt_values("missing.example") == []


@pytest.mark.parametrize("error", [dns.resolver.LifetimeTimeout, dns.resolver.NoNameservers])
async def test_a_timeout_or_server_failure_is_unavailable(resolve, error):
    resolve(raising(error))
    with pytest.raises(website_dns.DnsUnavailable):
        await website_dns.txt_values("slow.example")


async def test_test_zones_go_to_the_dev_nameserver(resolve, monkeypatch):
    asked = resolve(lambda name: FakeAnswer(None))
    monkeypatch.setattr(get_settings(), "dns_test_nameserver", "127.0.0.1:5353")
    assert await website_dns.txt_values("test.example") == []
    assert asked[-1].nameservers == ["127.0.0.1"] and asked[-1].port == 5353
    await website_dns.txt_values("example.com")
    assert asked[-1].nameservers != ["127.0.0.1"]


@pytest.fixture
async def dev_zone(monkeypatch: pytest.MonkeyPatch):
    """The development DNS zone on a free local port, queried over real UDP."""
    records: dict[str, list[str]] = {}
    transport = await dns_zone.serve_dns(records, "127.0.0.1", 0)
    port = transport.get_extra_info("sockname")[1]
    monkeypatch.setattr(get_settings(), "dns_test_nameserver", f"127.0.0.1:{port}")
    monkeypatch.setattr(get_settings(), "dns_timeout_seconds", 2.0)
    yield records
    transport.close()


async def test_the_test_zone_demo_end_to_end(client, sessionmaker, owner, dev_zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()

    before = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert before.json()["last_check_result"] == "not_found"

    dev_zone["test.example"] = ["v=spf1 -all", site["txt_record_value"]]
    await allow_next_check(sessionmaker, site["id"])
    after = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert after.json()["status"] == "verified"


async def test_the_dev_zone_serves_long_values_and_refuses_real_domains(dev_zone):
    long_value = "adify-site-verification=" + "a" * 300
    dev_zone["long.test"] = [long_value]
    assert await website_dns.txt_values("long.test") == [long_value]
    assert await website_dns.txt_values("other.test") == []

    query = dns.message.make_query("example.com", "TXT")
    reply = dns.message.from_wire(dns_zone.answer(dev_zone, query.to_wire()))
    assert reply.rcode() == dns.rcode.REFUSED


async def test_the_dev_zone_page_publishes_and_removes_records():
    app = dns_zone.create_app(dns_port=0)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://zone") as zone:
        published = await zone.post(
            "/records", data={"name": "Test.Example.", "value": "adify-site-verification=x"}
        )
        assert published.status_code == 303
        assert "adify-site-verification=x" in (await zone.get("/")).text
        assert (await zone.get("/api/records")).json() == {
            "test.example": ["adify-site-verification=x"]
        }
        refused = await zone.post("/api/records", json={"name": "example.com", "value": "x"})
        assert refused.status_code == 422
        await zone.post(
            "/records/delete", data={"name": "test.example", "value": "adify-site-verification=x"}
        )
        assert (await zone.get("/api/records")).json() == {}


# --- removing a website (ADY-043, FR-108) ------------------------------------------------


async def test_a_website_can_be_removed_and_added_again(client, owner):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()

    removed = await client.delete(f"{WEBSITES}/{site['id']}", headers=owner)

    assert removed.status_code == 204
    assert removed.content == b""
    assert (await client.get(WEBSITES, headers=owner)).json() == []
    again = await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})
    assert again.status_code == 201
    assert again.json()["id"] != site["id"]
    assert again.json()["txt_record_value"] != site["txt_record_value"]
    assert again.json()["status"] == "pending"


async def test_a_verified_website_can_be_removed(client, sessionmaker, owner, zone):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()
    zone["test.example"] = [site["txt_record_value"]]
    verified = await client.post(f"{WEBSITES}/{site['id']}/verify", headers=owner)
    assert verified.json()["status"] == "verified"

    assert (await client.delete(f"{WEBSITES}/{site['id']}", headers=owner)).status_code == 204

    assert (await client.get(WEBSITES, headers=owner)).json() == []
    async with sessionmaker() as session:
        assert await session.get(ConnectedWebsite, uuid.UUID(site["id"])) is None


async def test_only_the_chosen_website_is_removed(client, owner):
    first = (await client.post(WEBSITES, headers=owner, json={"domain": "one.example"})).json()
    await client.post(WEBSITES, headers=owner, json={"domain": "two.example"})

    await client.delete(f"{WEBSITES}/{first['id']}", headers=owner)

    assert [s["domain"] for s in (await client.get(WEBSITES, headers=owner)).json()] == [
        "two.example"
    ]


async def test_a_website_cannot_be_removed_by_someone_else(client, owner, stranger):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()

    response = await client.delete(f"{WEBSITES}/{site['id']}", headers=stranger)

    assert response.status_code == 404
    assert response.json()["detail"][0]["type"] == "website_not_found"
    assert len((await client.get(WEBSITES, headers=owner)).json()) == 1


async def test_removing_a_missing_website_is_not_found(client, owner):
    response = await client.delete(f"{WEBSITES}/{uuid.uuid4()}", headers=owner)

    assert response.status_code == 404
    assert (await client.delete(f"{WEBSITES}/not-an-id", headers=owner)).status_code == 422


async def test_removing_needs_a_signed_in_participant(client, owner):
    site = (await client.post(WEBSITES, headers=owner, json={"domain": "test.example"})).json()

    assert (await client.delete(f"{WEBSITES}/{site['id']}")).status_code == 401
    assert len((await client.get(WEBSITES, headers=owner)).json()) == 1
