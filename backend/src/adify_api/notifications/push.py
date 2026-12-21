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
happened. During an HTTP request pushes are queued and sent after the response
(``PushDispatchMiddleware``), concurrently and within ``PUSH_DEADLINE_SECONDS``. FCM
answering that a token is no longer valid deletes that device.
"""

import asyncio
import json
import logging
import re
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Protocol

import httpx
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.types import ASGIApp, Receive, Scope, Send

from adify_api.core.config import get_settings
from adify_api.core.db import get_sessionmaker
from adify_api.notifications.models import PushDevice

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
SEND_TIMEOUT_SECONDS = 10.0
# All the pushes of one request or job step, sent at once, give up after this long.
PUSH_DEADLINE_SECONDS = 15.0
# An account keeps its most recently registered devices; older registrations are dropped.
MAX_DEVICES = 10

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

    Only the FCM error code decides: ``UNREGISTERED`` means the app was uninstalled or the
    token expired, and ``INVALID_ARGUMENT`` counts only when it is about ``message.token``.
    A bare HTTP 404 or ``NOT_FOUND`` also comes from a wrong project id or a disabled API,
    and a malformed message is our fault, not the device's: those keep the token.
    """
    try:
        error = response.json().get("error", {})
    except (ValueError, AttributeError):
        return False
    if not isinstance(error, dict):
        return False
    details = [d for d in error.get("details") or [] if isinstance(d, dict)]
    codes = {d.get("errorCode") for d in details}
    if "UNREGISTERED" in codes:
        return True
    if "INVALID_ARGUMENT" in codes or error.get("status") == "INVALID_ARGUMENT":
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


def _upsert(dialect: str, values: dict[str, Any]):
    """``INSERT … ON CONFLICT (token) DO UPDATE``: two installs racing to register the same
    new token both succeed instead of one hitting the unique constraint."""
    insert = postgresql_insert if dialect == "postgresql" else sqlite_insert
    statement = insert(PushDevice).values(**values)
    return statement.on_conflict_do_update(
        index_elements=["token"],
        set_={
            "account_id": statement.excluded.account_id,
            "platform": statement.excluded.platform,
            "last_seen_at": statement.excluded.last_seen_at,
        },
    )


async def register_device(
    session: AsyncSession, account_id: uuid.UUID, token: str, platform: str = "android"
) -> None:
    """Save the token for this account; a token signed in elsewhere before moves here.

    An account keeps its ``MAX_DEVICES`` most recently registered devices; older ones go.
    """
    now = datetime.now(UTC)
    await session.execute(
        _upsert(
            session.get_bind().dialect.name,
            {
                "id": uuid.uuid4(),
                "account_id": account_id,
                "token": token,
                "platform": platform,
                "created_at": now,
                "last_seen_at": now,
            },
        )
    )
    keep = (
        select(PushDevice.id)
        .where(PushDevice.account_id == account_id)
        .order_by(PushDevice.last_seen_at.desc(), PushDevice.id.desc())
        .limit(MAX_DEVICES)
    )
    await session.execute(
        delete(PushDevice).where(PushDevice.account_id == account_id, PushDevice.id.not_in(keep))
    )
    await session.commit()


async def unregister_device(session: AsyncSession, account_id: uuid.UUID, token: str) -> None:
    """Forget the caller's own token; another account's token or an unknown one is left."""
    await session.execute(
        delete(PushDevice).where(PushDevice.token == token, PushDevice.account_id == account_id)
    )
    await session.commit()


# Pushes raised while an HTTP request is handled wait here until its response is sent.
_pending: ContextVar[list[tuple[list[uuid.UUID], PushMessage]] | None] = ContextVar(
    "adify_pending_pushes", default=None
)
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def use_sessionmaker(maker: async_sessionmaker[AsyncSession] | None) -> None:
    """The database the after-response pushes use (tests point it at theirs)."""
    global _sessionmaker
    _sessionmaker = maker


async def push_to_accounts(
    session: AsyncSession, account_ids: list[uuid.UUID], message: PushMessage
) -> None:
    """Push to every device of these accounts. Call it after the action is committed.

    During an HTTP request the push is only queued: ``PushDispatchMiddleware`` sends it once
    the response is out, so neither the response nor the realtime update waits for FCM.
    Elsewhere (the cron jobs) it is sent now with ``session``. It never raises.
    """
    pending = _pending.get()
    if pending is not None:
        pending.append((list(account_ids), message))
        return
    await _deliver(session, [(list(account_ids), message)])


async def push_to_account(
    session: AsyncSession, account_id: uuid.UUID, message: PushMessage
) -> None:
    await push_to_accounts(session, [account_id], message)


async def _send_one(
    sender: PushSender, device_id: uuid.UUID, token: str, message: PushMessage
) -> tuple[uuid.UUID, PushResult]:
    try:
        return device_id, await sender.send(token, message)
    except Exception as error:  # one device never stops the others
        logger.warning("Push to device %s failed: %s", device_id, error)
        return device_id, PushResult.FAILED


async def _deliver(session: AsyncSession, items: list[tuple[list[uuid.UUID], PushMessage]]) -> int:
    """Send every item to every device of its accounts at once, all within
    ``PUSH_DEADLINE_SECONDS``; returns how many FCM accepted. Rejected tokens are deleted."""
    try:
        sends: list[tuple[uuid.UUID, str, PushMessage]] = []
        for account_ids, message in items:
            rows = await session.execute(
                select(PushDevice.id, PushDevice.token)
                .where(PushDevice.account_id.in_(account_ids))
                .order_by(PushDevice.created_at, PushDevice.id)
            )
            sends.extend((device_id, token, message) for device_id, token in rows)
        # Ends the read, so no database connection is held while waiting for FCM.
        await session.commit()
        if not sends:
            return 0
        sender = get_push_sender()
        tasks = [
            asyncio.create_task(_send_one(sender, device_id, token, message))
            for device_id, token, message in sends
        ]
        done, late = await asyncio.wait(tasks, timeout=PUSH_DEADLINE_SECONDS)
        for task in late:
            task.cancel()
        if late:
            logger.warning("%s push(es) did not finish in time and were dropped", len(late))
        results = [task.result() for task in done]
        stale = [device_id for device_id, result in results if result == PushResult.INVALID_TOKEN]
        if stale:
            logger.info("Deleting %s push device(s) FCM no longer accepts", len(stale))
            await session.execute(delete(PushDevice).where(PushDevice.id.in_(stale)))
            await session.commit()
        return sum(result == PushResult.SENT for _, result in results)
    except SQLAlchemyError:
        logger.exception("Could not send %s push(es)", len(items))
        await session.rollback()
        return 0
    except Exception:  # a push never breaks the action
        logger.exception("Could not send %s push(es)", len(items))
        return 0


async def flush(items: list[tuple[list[uuid.UUID], PushMessage]]) -> int:
    """Send queued pushes with a session of their own; never raises."""
    if not items:
        return 0
    try:
        async with (_sessionmaker or get_sessionmaker())() as session:
            return await _deliver(session, items)
    except Exception:  # a push never breaks the action
        logger.exception("Could not send %s queued push(es)", len(items))
        return 0


# Flushes of failed requests, kept referenced until they finish.
_flushes: set[asyncio.Task[int]] = set()


async def drain() -> None:
    """Wait for the flushes still running in the background (tests)."""
    while _flushes:
        await asyncio.wait(set(_flushes))


class PushDispatchMiddleware:
    """Sends the pushes an HTTP request raised after its response, like a background task:
    the client has its answer and the realtime update has gone out before FCM is called.

    A queued push belongs to an action that is already committed, so it is sent even when
    the request fails later. The 500 answer to an unhandled error is written outside this
    middleware; the flush then runs as a task of its own so that answer does not wait.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        pending: list[tuple[list[uuid.UUID], PushMessage]] = []
        reset = _pending.set(pending)
        try:
            await self.app(scope, receive, send)
        except BaseException:
            _pending.reset(reset)
            if pending:
                task = asyncio.create_task(flush(pending))
                _flushes.add(task)
                task.add_done_callback(_flushes.discard)
            raise
        _pending.reset(reset)
        await flush(pending)
