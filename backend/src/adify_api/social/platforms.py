"""OAuth 2.0 authorization-code flow for the social platforms of SW-004.

Each platform is described once: its endpoints, scopes, and how to read the account from
its identity response. A platform is offered only with an integration behind it: a client
registered with the platform, or in development the OAuth test provider, which serves the
same responses on local URLs (``adify_api.dev.oauth_mock``).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import httpx

from adify_api.core.config import get_settings

logger = logging.getLogger(__name__)

# Tests send provider calls to the OAuth test provider app through this transport.
transport: httpx.AsyncBaseTransport | None = None


class OAuthError(Exception):
    """The platform did not confirm an account. The message never contains a token."""


class NoIdentity(OAuthError):
    """Authorization worked, but the platform returned no account to verify (FR-075)."""


@dataclass(frozen=True)
class Identity:
    external_id: str
    handle: str | None = None
    display_name: str | None = None
    profile_url: str | None = None


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    authorize_url: str
    token_url: str
    identity_url: str
    scopes: tuple[str, ...]
    parse: Callable[[dict[str, Any]], Identity | None]
    identity_params: dict[str, str] = field(default_factory=dict)
    authorize_params: dict[str, str] = field(default_factory=dict)
    # TikTok calls the client id ``client_key`` and separates scopes with commas.
    client_id_param: str = "client_id"
    scope_separator: str = " "
    # Twitch's API wants the client id on every call besides the bearer token.
    client_id_header: str | None = None


def _text(value: Any) -> str | None:
    return str(value).strip() or None if value is not None else None


def _first(items: Any) -> dict[str, Any] | None:
    return items[0] if isinstance(items, list) and items and isinstance(items[0], dict) else None


def _youtube(body: dict[str, Any]) -> Identity | None:
    # A Google account without a channel has nothing to verify.
    channel = _first(body.get("items"))
    if not channel or not channel.get("id"):
        return None
    snippet = channel.get("snippet") or {}
    handle = _text(snippet.get("customUrl"))
    path = handle if handle and handle.startswith("@") else f"channel/{channel['id']}"
    return Identity(
        external_id=str(channel["id"]),
        handle=handle,
        display_name=_text(snippet.get("title")),
        profile_url=f"https://www.youtube.com/{path}",
    )


def _twitch(body: dict[str, Any]) -> Identity | None:
    user = _first(body.get("data"))
    if not user or not user.get("id"):
        return None
    login = _text(user.get("login"))
    return Identity(
        external_id=str(user["id"]),
        handle=login,
        display_name=_text(user.get("display_name")),
        profile_url=f"https://www.twitch.tv/{login}" if login else None,
    )


def _instagram(body: dict[str, Any]) -> Identity | None:
    user_id = body.get("user_id") or body.get("id")
    if not user_id:
        return None
    username = _text(body.get("username"))
    return Identity(
        external_id=str(user_id),
        handle=username,
        profile_url=f"https://www.instagram.com/{username}" if username else None,
    )


def _facebook(body: dict[str, Any]) -> Identity | None:
    if not body.get("id"):
        return None
    return Identity(external_id=str(body["id"]), display_name=_text(body.get("name")))


def _discord(body: dict[str, Any]) -> Identity | None:
    if not body.get("id"):
        return None
    return Identity(
        external_id=str(body["id"]),
        handle=_text(body.get("username")),
        display_name=_text(body.get("global_name")),
    )


def _tiktok(body: dict[str, Any]) -> Identity | None:
    user = (body.get("data") or {}).get("user") or {}
    if not user.get("open_id"):
        return None
    return Identity(external_id=str(user["open_id"]), display_name=_text(user.get("display_name")))


def _linkedin(body: dict[str, Any]) -> Identity | None:
    if not body.get("sub"):
        return None
    return Identity(external_id=str(body["sub"]), display_name=_text(body.get("name")))


# FR-071 order. Scopes are the smallest that still name the account.
PLATFORMS: dict[str, Platform] = {
    platform.key: platform
    for platform in (
        Platform(
            key="youtube",
            name="YouTube",
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",
            identity_url="https://www.googleapis.com/youtube/v3/channels",
            scopes=("https://www.googleapis.com/auth/youtube.readonly",),
            parse=_youtube,
            identity_params={"part": "snippet", "mine": "true"},
            # Lets the user pick another Google account or brand channel each time (FR-073).
            authorize_params={"prompt": "select_account"},
        ),
        Platform(
            key="twitch",
            name="Twitch",
            authorize_url="https://id.twitch.tv/oauth2/authorize",
            token_url="https://id.twitch.tv/oauth2/token",
            identity_url="https://api.twitch.tv/helix/users",
            scopes=(),
            parse=_twitch,
            authorize_params={"force_verify": "true"},
            client_id_header="Client-Id",
        ),
        Platform(
            key="instagram",
            name="Instagram",
            authorize_url="https://www.instagram.com/oauth/authorize",
            token_url="https://api.instagram.com/oauth/access_token",
            identity_url="https://graph.instagram.com/me",
            scopes=("instagram_business_basic",),
            parse=_instagram,
            identity_params={"fields": "user_id,username"},
        ),
        Platform(
            key="facebook",
            name="Facebook",
            authorize_url="https://www.facebook.com/dialog/oauth",
            token_url="https://graph.facebook.com/oauth/access_token",
            identity_url="https://graph.facebook.com/me",
            scopes=("public_profile",),
            parse=_facebook,
            identity_params={"fields": "id,name"},
        ),
        Platform(
            key="discord",
            name="Discord",
            authorize_url="https://discord.com/oauth2/authorize",
            token_url="https://discord.com/api/oauth2/token",
            identity_url="https://discord.com/api/users/@me",
            scopes=("identify",),
            parse=_discord,
        ),
        Platform(
            key="tiktok",
            name="TikTok",
            authorize_url="https://www.tiktok.com/v2/auth/authorize/",
            token_url="https://open.tiktokapis.com/v2/oauth/token/",
            identity_url="https://open.tiktokapis.com/v2/user/info/",
            scopes=("user.info.basic",),
            parse=_tiktok,
            identity_params={"fields": "open_id,display_name"},
            client_id_param="client_key",
            scope_separator=",",
        ),
        Platform(
            key="linkedin",
            name="LinkedIn",
            authorize_url="https://www.linkedin.com/oauth/v2/authorization",
            token_url="https://www.linkedin.com/oauth/v2/accessToken",
            identity_url="https://api.linkedin.com/v2/userinfo",
            scopes=("openid", "profile"),
            parse=_linkedin,
        ),
    )
}


@dataclass(frozen=True)
class Integration:
    """A platform together with the client and endpoints that reach it right now."""

    platform: Platform
    client_id: str
    client_secret: str = field(repr=False)
    authorize_url: str
    token_url: str
    identity_url: str
    test_provider: bool = False


def _names(value: str) -> set[str]:
    return {name.strip().lower() for name in value.split(",") if name.strip()}


def integration(key: str) -> Integration | None:
    """How to reach the platform, or ``None`` when it is not offered (SW-005)."""
    platform = PLATFORMS.get(key)
    if platform is None:
        return None
    settings = get_settings()
    client = settings.social_oauth_clients.get(key)
    if client is not None:
        return Integration(
            platform=platform,
            client_id=client.client_id,
            client_secret=client.client_secret.get_secret_value(),
            authorize_url=platform.authorize_url,
            token_url=platform.token_url,
            identity_url=platform.identity_url,
        )
    if key in _names(settings.social_mock_platforms) and settings.social_mock_url:
        base = settings.social_mock_url.rstrip("/")
        public = (settings.social_mock_public_url or base).rstrip("/")
        return Integration(
            platform=platform,
            client_id="adify-local",
            client_secret="adify-local",
            authorize_url=f"{public}/{key}/authorize",
            token_url=f"{base}/{key}/token",
            identity_url=f"{base}/{key}/identity",
            test_provider=True,
        )
    return None


def available() -> list[Integration]:
    return [found for key in PLATFORMS if (found := integration(key)) is not None]


def authorization_url(integration: Integration, state: str, redirect_uri: str) -> str:
    platform = integration.platform
    params = {
        "response_type": "code",
        platform.client_id_param: integration.client_id,
        "redirect_uri": redirect_uri,
        "state": state,
        **platform.authorize_params,
    }
    if platform.scopes:
        params["scope"] = platform.scope_separator.join(platform.scopes)
    return f"{integration.authorize_url}?{urlencode(params)}"


def _json(response: httpx.Response, step: str, name: str) -> dict[str, Any]:
    if response.status_code != 200:
        logger.warning("%s %s failed with HTTP %s", name, step, response.status_code)
        raise OAuthError(f"{name} answered the {step} with HTTP {response.status_code}.")
    try:
        body = response.json()
    except ValueError:
        raise OAuthError(f"{name} answered the {step} with a body that is not JSON.") from None
    if not isinstance(body, dict):
        raise OAuthError(f"{name} answered the {step} with an unexpected body.")
    return body


def _access_token(body: dict[str, Any]) -> str | None:
    # Instagram wraps its answer in a one-item ``data`` list.
    token = body.get("access_token") or (_first(body.get("data")) or {}).get("access_token")
    return token if isinstance(token, str) and token else None


async def fetch_identity(integration: Integration, code: str, redirect_uri: str) -> Identity:
    """Exchange the code, read who authorized, and let the token go out of scope (FR-105)."""
    platform = integration.platform
    try:
        async with httpx.AsyncClient(timeout=10, transport=transport) as client:
            exchanged = await client.post(
                integration.token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": redirect_uri,
                    platform.client_id_param: integration.client_id,
                    "client_secret": integration.client_secret,
                },
                headers={"Accept": "application/json"},
            )
            token = _access_token(_json(exchanged, "code exchange", platform.name))
            if token is None:
                raise OAuthError(f"{platform.name} returned no access token.")
            headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
            if platform.client_id_header:
                headers[platform.client_id_header] = integration.client_id
            answered = await client.get(
                integration.identity_url, params=platform.identity_params, headers=headers
            )
    except httpx.HTTPError as error:
        logger.warning("%s could not be reached: %s", platform.name, type(error).__name__)
        raise OAuthError(f"{platform.name} could not be reached.") from None
    identity = platform.parse(_json(answered, "identity request", platform.name))
    if identity is None:
        raise NoIdentity(f"{platform.name} returned no account to verify.")
    return identity
