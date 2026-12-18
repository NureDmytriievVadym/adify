import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.core.config import get_settings
from adify_api.core.security import JWT_ALGORITHM
from adify_api.social import platforms
from adify_api.social.models import SocialAccount
from adify_api.social.schemas import PlatformResponse, SocialAccountResponse

# The user has this long to finish the platform's consent screen.
STATE_LIFETIME = timedelta(minutes=10)
# Its own audience, so a connection state is never accepted as an access token.
STATE_AUDIENCE = "adify:social-connection"


class SocialError(Exception):
    def __init__(self, status_code: int, type_: str, msg: str) -> None:
        super().__init__(msg)
        self.status_code = status_code
        self.type = type_
        self.msg = msg


def _platform_name(key: str) -> str:
    platform = platforms.PLATFORMS.get(key)
    return platform.name if platform else "This platform"


def _not_offered(key: str) -> SocialError:
    return SocialError(
        404,
        "platform_unavailable",
        f"Verification unavailable: {_platform_name(key)} accounts can't be connected right now.",
    )


def _unconfirmed(key: str, status_code: int, reason: str) -> SocialError:
    # FR-075: one message for every failure; the rest of the account is left as it was.
    return SocialError(
        status_code,
        "verification_unavailable",
        f"Verification unavailable: {_platform_name(key)} {reason}. "
        "Nothing on your Adify account changed.",
    )


def _aware(moment: datetime) -> datetime:
    # SQLite in the tests returns naive timestamps; PostgreSQL keeps the zone.
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def redirect_uri() -> str:
    """The web page each platform sends the user back to; register it with every client."""
    return f"{get_settings().web_base_url}/account/social/callback"


def list_platforms() -> list[PlatformResponse]:
    return [
        PlatformResponse(key=found.platform.key, name=found.platform.name)
        for found in platforms.available()
    ]


def to_response(social: SocialAccount) -> SocialAccountResponse:
    return SocialAccountResponse(
        id=social.id,
        platform=social.platform,
        platform_name=_platform_name(social.platform),
        handle=social.handle,
        display_name=social.display_name,
        profile_url=social.profile_url,
        verified_at=_aware(social.verified_at),
        created_at=_aware(social.created_at),
    )


async def list_accounts(session: AsyncSession, account: Account) -> list[SocialAccount]:
    rank = {key: index for index, key in enumerate(platforms.PLATFORMS)}
    found = await session.scalars(
        select(SocialAccount)
        .where(SocialAccount.account_id == account.id)
        .order_by(SocialAccount.created_at, SocialAccount.id)
    )
    return sorted(found, key=lambda social: rank.get(social.platform, len(rank)))


async def get_account(
    session: AsyncSession, account: Account, social_id: uuid.UUID
) -> SocialAccount:
    social = await session.get(SocialAccount, social_id)
    # Another user's connection reads as missing, so ids reveal nothing.
    if social is None or social.account_id != account.id:
        raise SocialError(404, "social_account_not_found", "This account is not connected to you.")
    return social


async def start_connection(
    session: AsyncSession, account: Account, key: str, replace_id: uuid.UUID | None
) -> str:
    """The platform's consent URL, carrying a signed state tied to this user."""
    integration = platforms.integration(key)
    if integration is None:
        raise _not_offered(key)
    if replace_id is not None:
        replaced = await get_account(session, account, replace_id)
        if replaced.platform != key:
            raise SocialError(
                422,
                "replace_platform_mismatch",
                f"Replace a {_platform_name(replaced.platform)} account with another "
                f"{_platform_name(replaced.platform)} account.",
            )
    now = datetime.now(UTC)
    state = jwt.encode(
        {
            "acc": str(account.id),
            "platform": key,
            "replace": str(replace_id) if replace_id else None,
            "nonce": secrets.token_urlsafe(12),
            "aud": STATE_AUDIENCE,
            "iat": now,
            "exp": now + STATE_LIFETIME,
        },
        get_settings().jwt_secret,
        algorithm=JWT_ALGORITHM,
    )
    return platforms.authorization_url(integration, state, redirect_uri())


def _read_state(state: str, account: Account) -> dict[str, Any]:
    try:
        claims = jwt.decode(
            state,
            get_settings().jwt_secret,
            algorithms=[JWT_ALGORITHM],
            audience=STATE_AUDIENCE,
            options={"require": ["acc", "platform", "exp", "aud"]},
        )
    except jwt.PyJWTError:
        claims = None
    if not claims or claims["acc"] != str(account.id):
        raise SocialError(
            400,
            "invalid_state",
            "This connection attempt expired or was started by another user. "
            "Start again from your account page.",
        )
    return claims


def _cut(value: str | None, length: int) -> str | None:
    return value[:length] if value else None


async def complete_connection(
    session: AsyncSession, account: Account, state: str, code: str | None, error: str | None
) -> tuple[SocialAccount, bool]:
    """Record the account the platform confirmed; ``True`` when it replaced another one."""
    claims = _read_state(state, account)
    key = claims["platform"]
    integration = platforms.integration(key)
    if integration is None:
        raise _not_offered(key)
    if error or not code:
        raise _unconfirmed(key, 400, "did not confirm the account")
    try:
        identity = await platforms.fetch_identity(integration, code, redirect_uri())
    except platforms.NoIdentity:
        raise _unconfirmed(key, 422, "returned no account to verify") from None
    except platforms.OAuthError:
        raise _unconfirmed(key, 502, "did not confirm the account") from None

    social = await session.scalar(
        select(SocialAccount).where(
            SocialAccount.account_id == account.id,
            SocialAccount.platform == key,
            SocialAccount.external_id == identity.external_id,
        )
    )
    now = datetime.now(UTC)
    if social is None:
        social = SocialAccount(
            account_id=account.id, platform=key, external_id=identity.external_id
        )
        session.add(social)
    social.handle = _cut(identity.handle, 255)
    social.display_name = _cut(identity.display_name, 255)
    social.profile_url = _cut(identity.profile_url, 500)
    social.verified_at = now

    # FR-074: the old account goes only now that the new one is verified, so a failed
    # replacement leaves it connected.
    replaced = False
    if claims.get("replace"):
        old = await session.get(SocialAccount, uuid.UUID(claims["replace"]))
        if old is not None and old.account_id == account.id and old is not social:
            await session.delete(old)
            replaced = True
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise SocialError(
            409, "already_connected", "This account was just connected. Refresh the page."
        ) from None
    await session.refresh(social)
    return social, replaced


async def disconnect(session: AsyncSession, social: SocialAccount) -> None:
    await session.delete(social)
    await session.commit()
