"""ADY-060 (FR-128, SW-008): Android push notifications through Firebase Cloud Messaging.

Every in-app notification is also pushed to each registered device of its recipient, and a
new chat message is pushed on its own (it has no in-app notification). The message shape is
the contract with the Android app (``docs/story-60.md``):

- ``notification``: ``title`` and ``body``, shown by the system while the app is closed;
- ``android.notification.channel_id``: ``chats``, ``orders`` or ``disputes``;
- ``android.notification.tag``: ``chat-<chat id>`` for chat pushes, so one chat collapses
  into one entry;
- ``data``: ``kind`` and, when there is a page to open, ``link`` (the web path stored in
  ``Notification.link``, such as ``/chats/<id>``).

``ADIFY_FCM_SERVICE_ACCOUNT`` holds the Firebase service account (a path to its JSON file
or the JSON itself). Without it pushes are only logged, so development and tests need no
Firebase project. A push never raises to the caller: the action that caused it already
happened. FCM answering that a token is no longer valid deletes that device.
"""

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import httpx
from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.core.config import get_settings
from adify_api.notifications.models import PushDevice

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
SEND_TIMEOUT_SECONDS = 10.0

# A new chat message is pushed without an in-app notification, under its own kind.
CHAT_MESSAGE = "chat_message"

_CHAT_LINK = re.compile(r"^/chats/([0-9a-fA-F-]{36})$")


class Channel(StrEnum):
    """Android notification channels; the app creates one for each."""

    CHATS = "chats"
    ORDERS = "orders"
    DISPUTES = "disputes"


def channel_for(kind: str) -> Channel:
    if kind.startswith("chat_"):
        return Channel.CHATS
    if kind.startswith("dispute_"):
        return Channel.DISPUTES
    return Channel.ORDERS


@dataclass(frozen=True)
class PushMessage:
    kind: str
    title: str
    body: str
    link: str | None = None

    @property
    def channel(self) -> Channel:
        return channel_for(self.kind)

    @property
    def tag(self) -> str | None:
        """Pushes about one chat replace each other on the phone instead of piling up."""
        if self.channel == Channel.CHATS and self.link:
            if match := _CHAT_LINK.match(self.link):
                return f"chat-{match.group(1)}"
        return None

    def fcm_message(self, token: str) -> dict[str, Any]:
        """The FCM HTTP v1 ``message`` for one device."""
        android: dict[str, Any] = {"channel_id": self.channel.value}
        if self.tag:
            android["tag"] = self.tag
        data = {"kind": self.kind}
        if self.link:
            data["link"] = self.link
        return {
            "token": token,
            "notification": {"title": self.title, "body": self.body},
            "android": {"notification": android},
            "data": data,
        }


class PushResult(StrEnum):
    SENT = "sent"
    # FCM no longer knows the token: the app was uninstalled or the token was rotated.
    INVALID_TOKEN = "invalid_token"
    FAILED = "failed"


class PushSender(Protocol):
    async def send(self, token: str, message: PushMessage) -> PushResult: ...


class LoggingPushSender:
    """Used when Firebase is not configured: the push is only written to the log."""

    async def send(self, token: str, message: PushMessage) -> PushResult:
        logger.info(
            "Push not sent (ADIFY_FCM_SERVICE_ACCOUNT is not set): %s to …%s: %s",
            message.kind,
            token[-6:],
            message.title,
        )
        return PushResult.SENT


def load_service_account(value: str) -> dict[str, Any]:
    """The service account JSON, given inline or as a path to the file."""
    text = value.strip()
    if not text.startswith("{"):
        text = Path(text).expanduser().read_text(encoding="utf-8")
    info = json.loads(text)
    if not isinstance(info, dict) or not info.get("project_id"):
        raise ValueError("The Firebase service account JSON has no project_id.")
    return info


@dataclass
class _HttpxResponse:
    status: int
    headers: dict[str, str]
    data: bytes


@dataclass
class _HttpxRequest:
    """A ``google.auth.transport.Request`` over httpx, so google-auth needs no requests."""

    client: httpx.Client = field(default_factory=lambda: httpx.Client(timeout=10.0))

    def __call__(
        self,
        url: str,
        method: str = "GET",
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        **kwargs: Any,
    ) -> _HttpxResponse:
        from google.auth import exceptions

        try:
            response = self.client.request(
                method, url, content=body, headers=headers, timeout=timeout or 10.0
            )
        except httpx.HTTPError as error:
            raise exceptions.TransportError(str(error)) from error
        return _HttpxResponse(response.status_code, dict(response.headers), response.content)


class FcmPushSender:
    """FCM HTTP v1 with an OAuth token from the service account (refreshed when it ends)."""

    def __init__(
        self,
        service_account: dict[str, Any],
        client: httpx.AsyncClient | None = None,
        token_client: httpx.Client | None = None,
    ):
        from google.oauth2 import service_account as google_service_account

        self.project_id = str(service_account["project_id"])
        self._credentials = google_service_account.Credentials.from_service_account_info(
            service_account, scopes=[FCM_SCOPE]
        )
        self._client = client or httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS)
        self._token_request = _HttpxRequest(token_client) if token_client else _HttpxRequest()
        self._lock = asyncio.Lock()

    async def _access_token(self) -> str:
        async with self._lock:
            if not self._credentials.valid:
                # google-auth is synchronous; the refresh runs off the event loop.
                await asyncio.to_thread(self._credentials.refresh, self._token_request)
            return str(self._credentials.token)

    async def send(self, token: str, message: PushMessage) -> PushResult:
        try:
            access_token = await self._access_token()
            response = await self._client.post(
                FCM_SEND_URL.format(project=self.project_id),
                json={"message": message.fcm_message(token)},
                headers={"Authorization": f"Bearer {access_token}"},
            )
        except Exception as error:  # a push never breaks the action
            logger.warning("Could not reach FCM for %s: %s", message.kind, error)
            return PushResult.FAILED
        if response.is_success:
            return PushResult.SENT
        if token_rejected(response):
            return PushResult.INVALID_TOKEN
        logger.warning(
            "FCM refused %s with HTTP %s: %s",
            message.kind,
            response.status_code,
            response.text[:500],
        )
        return PushResult.FAILED


def token_rejected(response: httpx.Response) -> bool:
    """Whether FCM says the device token itself is no good (and the row should go).

    ``UNREGISTERED`` (HTTP 404) means the app was uninstalled or the token expired;
    ``INVALID_ARGUMENT`` counts only when it is about ``message.token``, since a malformed
    message is our fault, not the device's.
    """
    if response.status_code == 404:
        return True
    try:
        error = response.json().get("error", {})
    except ValueError:
        return False
    if not isinstance(error, dict):
        return False
    details = [d for d in error.get("details") or [] if isinstance(d, dict)]
    codes = {d.get("errorCode") for d in details} | {error.get("status")}
    if "UNREGISTERED" in codes or "NOT_FOUND" in codes:
        return True
    if "INVALID_ARGUMENT" in codes:
        fields = {
            violation.get("field")
            for detail in details
            for violation in detail.get("fieldViolations") or []
            if isinstance(violation, dict)
        }
        return (
            "message.token" in fields
            or "registration token" in str(error.get("message", "")).lower()
        )
    return False


_sender: PushSender | None = None


def get_push_sender() -> PushSender:
    """The FCM sender when Firebase is configured, otherwise the logging one."""
    global _sender
    if _sender is None:
        configured = get_settings().fcm_service_account.get_secret_value()
        if configured.strip():
            try:
                _sender = FcmPushSender(load_service_account(configured))
            except Exception as error:  # a bad config must not break actions
                logger.error("ADIFY_FCM_SERVICE_ACCOUNT is unusable; pushes are off: %s", error)
                _sender = LoggingPushSender()
        else:
            _sender = LoggingPushSender()
    return _sender


def use_push_sender(sender: PushSender | None) -> None:
    """Replace the sender (tests use a fake); ``None`` goes back to the configured one."""
    global _sender
    _sender = sender


async def register_device(
    session: AsyncSession, account_id: uuid.UUID, token: str, platform: str = "android"
) -> PushDevice:
    """Save the token for this account; a token signed in elsewhere before moves here."""
    now = datetime.now(UTC)
    device = await session.scalar(select(PushDevice).where(PushDevice.token == token))
    if device is None:
        device = PushDevice(account_id=account_id, token=token, platform=platform, created_at=now)
        session.add(device)
    device.account_id = account_id
    device.platform = platform
    device.last_seen_at = now
    await session.commit()
    return device


async def unregister_device(session: AsyncSession, account_id: uuid.UUID, token: str) -> None:
    """Forget the caller's own token; another account's token or an unknown one is left."""
    await session.execute(
        delete(PushDevice).where(PushDevice.token == token, PushDevice.account_id == account_id)
    )
    await session.commit()


async def push_to_accounts(
    session: AsyncSession, account_ids: list[uuid.UUID], message: PushMessage
) -> int:
    """Push to every device of these accounts; returns how many FCM accepted.

    Runs after the action is committed and never raises. Devices whose token FCM rejects
    are deleted.
    """
    try:
        devices = list(
            await session.scalars(
                select(PushDevice)
                .where(PushDevice.account_id.in_(account_ids))
                .order_by(PushDevice.created_at, PushDevice.id)
            )
        )
        if not devices:
            return 0
        sender = get_push_sender()
        sent = 0
        stale: list[uuid.UUID] = []
        for device in devices:
            try:
                result = await sender.send(device.token, message)
            except Exception as error:  # one device never stops the others
                logger.warning("Push to device %s failed: %s", device.id, error)
                continue
            if result == PushResult.SENT:
                sent += 1
            elif result == PushResult.INVALID_TOKEN:
                stale.append(device.id)
        if stale:
            logger.info("Deleting %s push device(s) FCM no longer accepts", len(stale))
            await session.execute(delete(PushDevice).where(PushDevice.id.in_(stale)))
            await session.commit()
        return sent
    except SQLAlchemyError:
        logger.exception("Could not send the %s push", message.kind)
        await session.rollback()
        return 0
    except Exception:  # a push never breaks the action
        logger.exception("Could not send the %s push", message.kind)
        return 0


async def push_to_account(
    session: AsyncSession, account_id: uuid.UUID, message: PushMessage
) -> int:
    return await push_to_accounts(session, [account_id], message)
