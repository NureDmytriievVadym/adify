from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import select, update
from test_orders import sign_up

from adify_api.accounts.models import Account, AccountRole
from adify_api.core.config import Settings, SocialOAuthClient, get_settings
from adify_api.dev import oauth_mock
from adify_api.social import platforms
from adify_api.social.models import SocialAccount

pytestmark = pytest.mark.anyio

SOCIAL = "/api/v1/accounts/me/social-accounts"
ALL = ",".join(platforms.PLATFORMS)
WEB = "http://localhost:5173"


@pytest.fixture
async def owner(client, sessionmaker):
    return await sign_up(
        client, sessionmaker, "provider", "social.owner@example.com", "+380674000001"
    )


@pytest.fixture
async def stranger(client, sessionmaker):
    return await sign_up(
        client, sessionmaker, "customer", "social.stranger@example.com", "+380674000002"
    )


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    settings = get_settings()
    monkeypatch.setattr(settings, "web_base_url", WEB)
    monkeypatch.setattr(settings, "social_oauth_clients", {})
    monkeypatch.setattr(settings, "social_mock_platforms", "")
    monkeypatch.setattr(settings, "social_mock_url", "")
    monkeypatch.setattr(settings, "social_mock_public_url", "")
    return settings


@pytest.fixture
def provider_app(settings, monkeypatch: pytest.MonkeyPatch):
    """Every platform goes through the OAuth test provider, as in Docker Compose."""
    app = oauth_mock.create_app()
    monkeypatch.setattr(settings, "social_mock_platforms", ALL)
    monkeypatch.setattr(settings, "social_mock_url", "http://oauth-mock:8000")
    monkeypatch.setattr(settings, "social_mock_public_url", "http://localhost:8096")
    monkeypatch.setattr(platforms, "transport", httpx.ASGITransport(app=app))
    return app


async def start(client, headers, platform="youtube", replace_id=None) -> str:
    body = {"platform": platform, "replace_id": replace_id}
    response = await client.post(f"{SOCIAL}/connect", headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["authorize_url"]


async def consent(app, authorize_url: str, decision="allow", account="adify-creator") -> dict:
    """What the browser brings back to the callback page after the consent screen."""
    url = urlsplit(authorize_url)
    query = {key: values[0] for key, values in parse_qs(url.query).items()}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost:8096"
    ) as browser:
        page = await browser.get(url.path, params=query)
        assert page.status_code == 200, page.text
        answer = await browser.post(
            url.path,
            data={
                "redirect_uri": query["redirect_uri"],
                "state": query["state"],
                "decision": decision,
                "account": account,
            },
        )
    location = urlsplit(answer.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == query["redirect_uri"]
    return {key: values[0] for key, values in parse_qs(location.query).items()}


async def finish(client, headers, returned: dict) -> httpx.Response:
    body = {key: returned.get(key) for key in ("state", "code", "error")}
    return await client.post(f"{SOCIAL}/callback", headers=headers, json=body)


async def connect(client, app, headers, platform="youtube", account="adify-creator", replace=None):
    returned = await consent(app, await start(client, headers, platform, replace), account=account)
    response = await finish(client, headers, returned)
    assert response.status_code == 200, response.text
    return response.json()


async def test_no_platform_is_offered_without_an_integration(client, owner, settings):
    assert (await client.get(f"{SOCIAL}/platforms", headers=owner)).json() == []
    refused = await client.post(f"{SOCIAL}/connect", headers=owner, json={"platform": "youtube"})
    assert refused.status_code == 404
    assert refused.json()["detail"][0] == {
        "loc": ["body"],
        "msg": "Verification unavailable: YouTube accounts can't be connected right now.",
        "type": "platform_unavailable",
    }


async def test_a_registered_client_offers_the_real_consent_screen(client, owner, settings):
    settings.social_oauth_clients = {
        "youtube": SocialOAuthClient(client_id="google-client", client_secret="google-secret")
    }
    offered = await client.get(f"{SOCIAL}/platforms", headers=owner)
    assert offered.json() == [{"key": "youtube", "name": "YouTube"}]

    url = urlsplit(await start(client, owner))
    query = parse_qs(url.query)
    assert (
        f"{url.scheme}://{url.netloc}{url.path}" == "https://accounts.google.com/o/oauth2/v2/auth"
    )
    assert query["response_type"] == ["code"]
    assert query["client_id"] == ["google-client"]
    assert query["scope"] == ["https://www.googleapis.com/auth/youtube.readonly"]
    assert query["redirect_uri"] == [f"{WEB}/account/social/callback"]
    assert query["prompt"] == ["select_account"]
    assert "google-secret" not in url.query


async def test_the_test_provider_offers_every_platform_in_srs_order(client, owner, provider_app):
    offered = await client.get(f"{SOCIAL}/platforms", headers=owner)
    assert [item["name"] for item in offered.json()] == [
        "YouTube",
        "Twitch",
        "Instagram",
        "Facebook",
        "Discord",
        "TikTok",
        "LinkedIn",
    ]
    # The browser opens the provider on the host port; the API calls it on the network.
    assert (await start(client, owner)).startswith("http://localhost:8096/youtube/authorize?")


async def test_connecting_youtube_records_a_verified_ownership_claim(client, owner, provider_app):
    result = await connect(client, provider_app, owner, account="DigitalDaily")
    assert result["replaced"] is False
    connected = result["account"]
    assert connected["platform"] == "youtube"
    assert connected["platform_name"] == "YouTube"
    assert connected["handle"] == "@DigitalDaily"
    assert connected["display_name"] == "DigitalDaily"
    assert connected["profile_url"] == "https://www.youtube.com/@DigitalDaily"
    verified = datetime.fromisoformat(connected["verified_at"])
    assert datetime.now(UTC) - verified < timedelta(minutes=1)

    listed = (await client.get(SOCIAL, headers=owner)).json()
    assert listed == [connected]


async def test_the_badge_carries_ownership_only(client, owner, provider_app):
    # FR-072: nothing about audience, performance or traffic is returned or stored.
    connected = (await connect(client, provider_app, owner))["account"]
    assert set(connected) == {
        "id",
        "platform",
        "platform_name",
        "handle",
        "display_name",
        "profile_url",
        "verified_at",
        "created_at",
    }
    assert {column.name for column in SocialAccount.__table__.columns} == {
        "id",
        "account_id",
        "platform",
        "external_id",
        "handle",
        "display_name",
        "profile_url",
        "verified_at",
        "created_at",
    }


async def test_no_oauth_token_is_stored(client, sessionmaker, owner, settings, monkeypatch):
    # FR-105: the token the platform issues appears nowhere in the saved row.
    issued: list[str] = []
    provider = oauth_mock.create_app()
    inner = httpx.ASGITransport(app=provider)

    async def handler(request: httpx.Request) -> httpx.Response:
        response = await inner.handle_async_request(request)
        await response.aread()
        if request.url.path.endswith("/token"):
            issued.append(response.json()["access_token"])
        return response

    monkeypatch.setattr(settings, "social_mock_platforms", "youtube")
    monkeypatch.setattr(settings, "social_mock_url", "http://oauth-mock:8000")
    monkeypatch.setattr(platforms, "transport", httpx.MockTransport(handler))
    await connect(client, provider, owner)

    assert len(issued) == 1
    async with sessionmaker() as session:
        row = (await session.scalars(select(SocialAccount))).one()
    saved = " ".join(str(getattr(row, column.name)) for column in SocialAccount.__table__.columns)
    assert issued[0] not in saved


async def test_several_accounts_on_one_platform(client, owner, provider_app):
    # FR-073: another account name on the consent screen is another YouTube account.
    first = (await connect(client, provider_app, owner, account="DigitalDaily"))["account"]
    second = (await connect(client, provider_app, owner, account="DailyShorts"))["account"]
    again = (await connect(client, provider_app, owner, account="DigitalDaily"))["account"]
    await connect(client, provider_app, owner, platform="twitch", account="DigitalDaily")

    assert again["id"] == first["id"]
    assert again["verified_at"] >= first["verified_at"]
    listed = (await client.get(SOCIAL, headers=owner)).json()
    assert [(item["platform"], item["display_name"]) for item in listed] == [
        ("youtube", "DigitalDaily"),
        ("youtube", "DailyShorts"),
        ("twitch", "DigitalDaily"),
    ]
    assert second["id"] != first["id"]


async def test_disconnecting_an_account(client, owner, stranger, provider_app):
    kept = (await connect(client, provider_app, owner, account="DigitalDaily"))["account"]
    gone = (await connect(client, provider_app, owner, account="DailyShorts"))["account"]

    # Another user's connection reads as missing.
    assert (await client.delete(f"{SOCIAL}/{gone['id']}", headers=stranger)).status_code == 404
    assert (await client.delete(f"{SOCIAL}/{gone['id']}", headers=owner)).status_code == 204
    assert (await client.delete(f"{SOCIAL}/{gone['id']}", headers=owner)).status_code == 404
    assert [item["id"] for item in (await client.get(SOCIAL, headers=owner)).json()] == [kept["id"]]


async def test_replacing_an_account(client, owner, provider_app):
    # FR-074: the old account goes only once the new one is verified.
    old = (await connect(client, provider_app, owner, account="DigitalDaily"))["account"]
    cancelled = await consent(
        provider_app, await start(client, owner, replace_id=old["id"]), decision="cancel"
    )
    assert (await finish(client, owner, cancelled)).status_code == 400
    assert [item["id"] for item in (await client.get(SOCIAL, headers=owner)).json()] == [old["id"]]

    result = await connect(client, provider_app, owner, account="NewChannel", replace=old["id"])
    assert result["replaced"] is True
    listed = (await client.get(SOCIAL, headers=owner)).json()
    assert [item["display_name"] for item in listed] == ["NewChannel"]


async def test_reauthorizing_the_same_account_is_not_a_replacement(client, owner, provider_app):
    old = (await connect(client, provider_app, owner, account="DigitalDaily"))["account"]
    result = await connect(client, provider_app, owner, account="DigitalDaily", replace=old["id"])
    assert result["replaced"] is False
    assert result["account"]["id"] == old["id"]


async def test_a_replacement_stays_on_the_same_platform(client, owner, stranger, provider_app):
    old = (await connect(client, provider_app, owner))["account"]
    body = {"platform": "twitch", "replace_id": old["id"]}
    mismatch = await client.post(f"{SOCIAL}/connect", headers=owner, json=body)
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"][0]["type"] == "replace_platform_mismatch"

    body = {"platform": "youtube", "replace_id": old["id"]}
    foreign = await client.post(f"{SOCIAL}/connect", headers=stranger, json=body)
    assert foreign.status_code == 404


async def test_cancelled_consent_shows_verification_unavailable(client, owner, provider_app):
    returned = await consent(provider_app, await start(client, owner), decision="cancel")
    assert returned["error"] == "access_denied"
    response = await finish(client, owner, returned)
    assert response.status_code == 400
    assert response.json()["detail"][0] == {
        "loc": ["body"],
        "msg": "Verification unavailable: YouTube did not confirm the account. "
        "Nothing on your Adify account changed.",
        "type": "verification_unavailable",
    }
    assert (await client.get(SOCIAL, headers=owner)).json() == []


async def test_a_code_works_once(client, owner, provider_app):
    returned = await consent(provider_app, await start(client, owner))
    assert (await finish(client, owner, returned)).status_code == 200
    replayed = await finish(client, owner, returned)
    assert replayed.status_code == 502
    assert replayed.json()["detail"][0]["type"] == "verification_unavailable"


async def test_the_state_belongs_to_the_user_who_started(client, owner, stranger, provider_app):
    returned = await consent(provider_app, await start(client, owner))
    response = await finish(client, stranger, returned)
    assert response.status_code == 400
    assert response.json()["detail"][0]["type"] == "invalid_state"
    assert (await client.get(SOCIAL, headers=stranger)).json() == []


async def test_an_expired_or_forged_state_is_refused(client, owner, provider_app, settings):
    returned = await consent(provider_app, await start(client, owner))
    claims = jwt.decode(
        returned["state"],
        settings.jwt_secret,
        algorithms=["HS256"],
        audience="adify:social-connection",
    )
    claims["exp"] = datetime.now(UTC) - timedelta(seconds=1)
    expired = jwt.encode(claims, settings.jwt_secret, algorithm="HS256")
    forged = jwt.encode(
        {**claims, "exp": datetime.now(UTC) + timedelta(minutes=5)},
        "another-secret-of-thirty-two-bytes",
    )
    for state in (expired, forged, "not-a-state"):
        response = await finish(client, owner, {**returned, "state": state})
        assert response.status_code == 400
        assert response.json()["detail"][0]["type"] == "invalid_state"


async def test_a_state_is_not_an_access_token(client, owner, provider_app):
    state = parse_qs(urlsplit(await start(client, owner)).query)["state"][0]
    response = await client.get(SOCIAL, headers={"Authorization": f"Bearer {state}"})
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("status_code", "body"),
    [(500, {"error": "server_error"}), (200, {"token_type": "bearer"}), (200, ["unexpected"])],
)
async def test_a_failing_platform_changes_nothing(
    client, owner, provider_app, monkeypatch, status_code, body
):
    returned = await consent(provider_app, await start(client, owner))
    monkeypatch.setattr(
        platforms,
        "transport",
        httpx.MockTransport(lambda request: httpx.Response(status_code, json=body)),
    )
    response = await finish(client, owner, returned)
    assert response.status_code == 502
    assert response.json()["detail"][0]["type"] == "verification_unavailable"
    assert (await client.get(SOCIAL, headers=owner)).json() == []


async def test_an_unreachable_platform_changes_nothing(client, owner, provider_app, monkeypatch):
    returned = await consent(provider_app, await start(client, owner))

    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out", request=request)

    monkeypatch.setattr(platforms, "transport", httpx.MockTransport(unreachable))
    response = await finish(client, owner, returned)
    assert response.status_code == 502
    assert "Nothing on your Adify account changed." in response.json()["detail"][0]["msg"]


async def test_a_google_account_without_a_channel_is_not_verified(
    client, owner, provider_app, monkeypatch
):
    # FR-075: no usable identity claim, so nothing is shown as verified.
    returned = await consent(provider_app, await start(client, owner))

    def no_channel(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/token"):
            return httpx.Response(200, json={"access_token": "token"})
        return httpx.Response(200, json={"kind": "youtube#channelListResponse", "items": []})

    monkeypatch.setattr(platforms, "transport", httpx.MockTransport(no_channel))
    response = await finish(client, owner, returned)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"].startswith(
        "Verification unavailable: YouTube returned no account to verify."
    )
    assert (await client.get(SOCIAL, headers=owner)).json() == []


@pytest.mark.parametrize(
    ("platform", "handle", "display_name", "profile_url"),
    [
        ("youtube", "@Creator", "Creator", "https://www.youtube.com/@Creator"),
        ("twitch", "creator", "Creator", "https://www.twitch.tv/creator"),
        ("instagram", "creator", None, "https://www.instagram.com/creator"),
        ("facebook", None, "Creator", None),
        ("discord", "creator", "Creator", None),
        ("tiktok", None, "Creator", None),
        ("linkedin", None, "Creator", None),
    ],
)
async def test_every_platform_names_the_account(
    client, owner, provider_app, platform, handle, display_name, profile_url
):
    connected = (await connect(client, provider_app, owner, platform, account="Creator"))["account"]
    assert connected["platform"] == platform
    assert (connected["handle"], connected["display_name"], connected["profile_url"]) == (
        handle,
        display_name,
        profile_url,
    )


async def test_requests_follow_each_platform_s_conventions(client, owner, settings, monkeypatch):
    seen: list[httpx.Request] = []

    def platform(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"access_token": "token"})
        if request.url.host == "api.twitch.tv":
            return httpx.Response(200, json={"data": [{"id": "1", "login": "creator"}]})
        return httpx.Response(200, json={"data": {"user": {"open_id": "-0001"}}})

    settings.social_oauth_clients = {
        "tiktok": SocialOAuthClient(client_id="tiktok-key", client_secret="tiktok-secret"),
        "twitch": SocialOAuthClient(client_id="twitch-id", client_secret="twitch-secret"),
    }
    monkeypatch.setattr(platforms, "transport", httpx.MockTransport(platform))

    tiktok = parse_qs(urlsplit(await start(client, owner, "tiktok")).query)
    assert tiktok["client_key"] == ["tiktok-key"] and "client_id" not in tiktok
    response = await finish(client, owner, {"state": tiktok["state"][0], "code": "c"})
    assert response.status_code == 200
    assert b"client_key=tiktok-key" in seen[0].content
    assert seen[1].url.params["fields"] == "open_id,display_name"

    twitch = parse_qs(urlsplit(await start(client, owner, "twitch")).query)
    assert "scope" not in twitch
    response = await finish(client, owner, {"state": twitch["state"][0], "code": "c"})
    assert response.status_code == 200
    assert seen[3].headers["Client-Id"] == "twitch-id"
    assert seen[3].headers["Authorization"] == "Bearer token"


async def test_staff_accounts_cannot_connect_social_accounts(
    client, sessionmaker, owner, provider_app
):
    async with sessionmaker() as session:
        await session.execute(
            update(Account)
            .where(Account.email == "social.owner@example.com")
            .values(role=AccountRole.MODERATOR)
        )
        await session.commit()
    assert (await client.get(f"{SOCIAL}/platforms", headers=owner)).status_code == 403
    refused = await client.post(f"{SOCIAL}/connect", headers=owner, json={"platform": "youtube"})
    assert refused.status_code == 403


def test_the_test_provider_is_refused_in_production(monkeypatch):
    monkeypatch.setenv("ADIFY_ENVIRONMENT", "production")
    monkeypatch.setenv("ADIFY_JWT_SECRET", "a-deployment-secret")
    monkeypatch.setenv("ADIFY_WEB_BASE_URL", "https://adify.example")
    monkeypatch.setenv("ADIFY_API_PUBLIC_URL", "https://api.adify.example")
    monkeypatch.setenv("ADIFY_CORS_ORIGINS", '["https://adify.example"]')
    monkeypatch.setenv("ADIFY_SOCIAL_MOCK_PLATFORMS", "youtube")
    with pytest.raises(ValidationError, match="development only"):
        Settings()


def test_oauth_clients_are_read_from_json(monkeypatch):
    monkeypatch.setenv(
        "ADIFY_SOCIAL_OAUTH_CLIENTS",
        '{"youtube": {"client_id": "id", "client_secret": "hunter2-value"}}',
    )
    clients = Settings().social_oauth_clients
    assert clients["youtube"].client_id == "id"
    assert "hunter2-value" not in repr(clients)


async def test_the_consent_page_explains_what_is_shared(provider_app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=provider_app), base_url="http://localhost:8096"
    ) as browser:
        page = await browser.get(
            "/youtube/authorize",
            params={
                "response_type": "code",
                "client_id": "adify-local",
                "redirect_uri": f"{WEB}/account/social/callback",
                "state": "s",
            },
        )
        assert "Sign in with YouTube" in page.text
        assert "does not get your" in page.text
        bad = await browser.get("/youtube/authorize", params={"response_type": "token"})
        assert bad.status_code == 400
        assert (await browser.get("/myspace/authorize")).status_code == 404
