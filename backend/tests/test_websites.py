import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from test_orders import sign_up

from adify_api.accounts.models import Account, AccountRole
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
