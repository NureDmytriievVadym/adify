"""ADY-060 (FR-128, SW-008): Android push notifications through Firebase Cloud Messaging.

The app registers its FCM token; every in-app notification is pushed to the recipient's
devices, a chat message is pushed to the other participant only, price changes notify the
other side, and the counter-evidence period of a dispute is reminded 24 hours before it
ends. No test talks to Firebase: ``conftest.pushes`` records what would be sent.
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import FakePushSender
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.dialects import postgresql
from test_dispute_decisions import ask_for_evidence
from test_disputes import dispute, end_evidence_period
from test_orders import OFFER, order_body, sign_up
from test_payments import FakeMono
from test_payouts import IBAN, save_iban
from test_platform_settings import staff
from test_start_work import create_order, pay

from adify_api import jobs
from adify_api.accounts.models import AccountRole
from adify_api.api.v1 import messages as messages_api
from adify_api.core.config import get_settings
from adify_api.notifications import push
from adify_api.notifications.models import PushDevice
from adify_api.orders import disputes
from adify_api.orders.dispute_models import DisputeEvidenceRequest, OrderDispute
from adify_api.payments.mono import get_mono

pytestmark = pytest.mark.anyio

DEVICES = "/api/v1/push-devices"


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
async def moderator(client, sessionmaker):
    return await staff(
        client, sessionmaker, AccountRole.MODERATOR, "moderator@example.com", "+380679990002"
    )


async def register(client: AsyncClient, headers, token: str, **body):
    return await client.put(
        DEVICES, json={"token": token, "platform": "android"} | body, headers=headers
    )


async def devices(sessionmaker) -> dict[str, uuid.UUID]:
    async with sessionmaker() as session:
        rows = await session.scalars(select(PushDevice))
        return {row.token: row.account_id for row in rows}


async def account_id(client: AsyncClient, headers) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/accounts/me", headers=headers)).json()["id"])


async def kinds(client: AsyncClient, headers) -> list[str]:
    return [n["kind"] for n in (await client.get("/api/v1/notifications", headers=headers)).json()]


async def start_chat(client: AsyncClient, customer, provider) -> str:
    listing = (await client.post("/api/v1/listings/offers", json=OFFER, headers=provider)).json()
    chat = await client.post(f"/api/v1/listings/{listing['id']}/chats", headers=customer)
    return chat.json()["id"]


# T1: device tokens


async def test_a_signed_in_user_registers_a_token_once(client, sessionmaker, customer):
    assert (await register(client, customer, "token-a")).status_code == 204
    assert (await register(client, customer, "token-a")).status_code == 204

    assert await devices(sessionmaker) == {"token-a": await account_id(client, customer)}


async def test_a_token_moves_to_whoever_signs_in_on_the_phone(
    client, sessionmaker, customer, provider
):
    await register(client, customer, "shared-phone")
    await register(client, provider, "shared-phone")

    assert await devices(sessionmaker) == {"shared-phone": await account_id(client, provider)}


async def test_one_account_can_have_several_devices(client, sessionmaker, customer):
    await register(client, customer, "phone")
    await register(client, customer, "tablet")

    assert set(await devices(sessionmaker)) == {"phone", "tablet"}


async def test_deleting_removes_only_your_own_token(client, sessionmaker, customer, provider):
    await register(client, customer, "mine")
    await register(client, provider, "theirs")

    assert (await client.delete(f"{DEVICES}/theirs", headers=customer)).status_code == 204
    assert (await client.delete(f"{DEVICES}/mine", headers=customer)).status_code == 204
    assert (await client.delete(f"{DEVICES}/mine", headers=customer)).status_code == 204
    assert (await client.delete(f"{DEVICES}/unknown", headers=customer)).status_code == 204

    assert set(await devices(sessionmaker)) == {"theirs"}


async def test_tokens_need_a_signed_in_user_and_a_known_platform(client, customer):
    assert (await client.put(DEVICES, json={"token": "t"})).status_code == 401
    assert (await client.delete(f"{DEVICES}/t")).status_code == 401
    assert (await register(client, customer, "t", platform="ios")).status_code == 422
    assert (await register(client, customer, "")).status_code == 422
    assert (await register(client, customer, "has space")).status_code == 422


async def test_registering_again_updates_the_same_row(client, sessionmaker, customer, provider):
    async def row() -> PushDevice:
        async with sessionmaker() as session:
            [device] = await session.scalars(select(PushDevice))
            return device

    await register(client, customer, "phone")
    first = await row()
    await register(client, customer, "phone")
    again = await row()
    await register(client, provider, "phone")
    moved = await row()

    assert first.id == again.id == moved.id
    assert first.created_at == again.created_at == moved.created_at
    assert first.last_seen_at < again.last_seen_at < moved.last_seen_at
    assert again.account_id == await account_id(client, customer)
    assert moved.account_id == await account_id(client, provider)


def test_postgres_registers_with_one_atomic_statement():
    """Two PUTs racing on a new token cannot be run on the shared SQLite connection; what
    makes them safe is that the insert itself resolves the conflict."""
    values = {"id": uuid.uuid4(), "account_id": uuid.uuid4(), "token": "t", "platform": "android"}

    sql = str(push._upsert("postgresql", values).compile(dialect=postgresql.dialect()))

    assert "ON CONFLICT (token) DO UPDATE SET account_id = excluded.account_id" in sql


async def test_an_account_keeps_its_ten_most_recent_devices(
    client, sessionmaker, customer, provider
):
    await register(client, provider, "someone-else")
    for number in range(10):
        await register(client, customer, f"phone-{number}")
    # Seen again, so phone-1 is now the oldest.
    await register(client, customer, "phone-0")
    assert len(await devices(sessionmaker)) == 11

    await register(client, customer, "phone-10")
    await register(client, customer, "phone-11")

    kept = {f"phone-{number}" for number in (0, 3, 4, 5, 6, 7, 8, 9, 10, 11)}
    assert set(await devices(sessionmaker)) == kept | {"someone-else"}


# T2: notifications are pushed


async def test_every_notification_is_pushed_with_its_channel_and_link(
    client, customer, provider, pushes: FakePushSender
):
    await register(client, provider, "provider-phone")
    await register(client, customer, "customer-phone")

    chat = await start_chat(client, customer, provider)

    [started] = pushes.to("provider-phone")
    assert started.kind == "chat_started"
    assert started.fcm_message("provider-phone") == {
        "token": "provider-phone",
        "notification": {"title": "New chat about your listing", "body": started.body},
        "android": {"notification": {"channel_id": "chats", "tag": f"chat-{chat}"}},
        "data": {"kind": "chat_started", "link": f"/chats/{chat}"},
    }
    assert pushes.to("customer-phone") == []

    order = (
        await client.post(f"/api/v1/chats/{chat}/orders", json=order_body(), headers=provider)
    ).json()
    [created] = pushes.to("customer-phone")
    assert created.kind == "order_created"
    message = created.fcm_message("customer-phone")
    assert message["android"] == {"notification": {"channel_id": "orders"}}
    assert message["data"] == {"kind": "order_created", "link": f"/orders/{order['id']}"}


@pytest.mark.parametrize(
    ("kind", "channel"),
    [
        ("chat_message", "chats"),
        ("chat_started", "chats"),
        ("dispute_opened", "disputes"),
        ("dispute_evidence_requested", "disputes"),
        ("dispute_resolved", "disputes"),
        ("dispute_evidence_reminder", "disputes"),
        ("order_paid", "orders"),
        ("price_change_proposed", "orders"),
        ("report_resolved", "orders"),
    ],
)
def test_the_channel_follows_the_kind(kind, channel):
    assert push.channel_for(kind) == channel


def test_a_notification_without_a_page_has_no_link():
    message = push.PushMessage("report_dismissed", "Your report was dismissed", "Thanks.")

    assert message.fcm_message("t")["data"] == {"kind": "report_dismissed"}


async def test_a_chat_message_is_pushed_to_the_other_participant_only(
    client, customer, provider, pushes: FakePushSender, outbox
):
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "provider-phone")
    await register(client, customer, "customer-phone")
    before = await kinds(client, provider)
    outbox.clear()

    sent = await client.post(
        f"/api/v1/chats/{chat}/messages", json={"text": "Hi!\n Is May free?"}, headers=customer
    )

    assert sent.status_code == 201
    [message] = pushes.to("provider-phone")
    assert message.kind == "chat_message"
    assert message.title == "Test customer 11"
    assert message.body == "Hi! Is May free?"
    assert message.fcm_message("provider-phone")["android"]["notification"] == {
        "channel_id": "chats",
        "tag": f"chat-{chat}",
    }
    assert message.fcm_message("provider-phone")["data"] == {
        "kind": "chat_message",
        "link": f"/chats/{chat}",
    }
    assert pushes.to("customer-phone") == []
    # A push only: the chat shows unread messages, so no notification row and no email.
    assert await kinds(client, provider) == before
    assert outbox == []


async def test_a_long_message_or_a_file_is_previewed(
    client, customer, provider, pushes: FakePushSender
):
    chat = await start_chat(client, customer, provider)
    await register(client, customer, "customer-phone")

    await client.post(f"/api/v1/chats/{chat}/messages", json={"text": "x" * 500}, headers=provider)
    await client.post(
        f"/api/v1/chats/{chat}/messages/with-attachments",
        files=[("files", ("brief.txt", b"The brief", "text/plain"))],
        headers=provider,
    )

    long, attachment = pushes.to("customer-phone")
    assert len(long.body) == 120 and long.body.endswith("…")
    assert attachment.body == "Sent an attachment"


async def test_a_price_proposal_and_its_answers_notify_the_other_side(
    client, customer, provider, pushes: FakePushSender, outbox
):
    order = await create_order(client, customer, provider, creative=False)
    await register(client, customer, "customer-phone")
    await register(client, provider, "provider-phone")
    url = f"/api/v1/orders/{order}/price-changes"

    proposed = await client.post(url, json={"price_uah": "3500"}, headers=provider)
    change = proposed.json()["price_changes"][0]["id"]

    [asked] = pushes.to("customer-phone")
    assert asked.kind == "price_change_proposed"
    assert "from 3,000 UAH to 3,500 UAH" in asked.body
    assert asked.fcm_message("t")["data"] == {
        "kind": "price_change_proposed",
        "link": f"/orders/{order}",
    }
    assert (await kinds(client, customer))[0] == "price_change_proposed"
    assert outbox[-1]["To"] == "customer@example.com"

    accepted = await client.post(f"{url}/{change}/accept", headers=customer)
    assert accepted.status_code == 200, accepted.text
    [answer] = pushes.to("provider-phone")
    assert answer.kind == "price_change_accepted"
    assert "accepted 3,500 UAH as the new price" in answer.body
    assert (await kinds(client, provider))[0] == "price_change_accepted"

    proposed = await client.post(url, json={"price_uah": "2000"}, headers=customer)
    second = proposed.json()["price_changes"][1]["id"]
    assert (await client.post(f"{url}/{second}/decline", headers=provider)).status_code == 200
    declined = pushes.to("customer-phone")[-1]
    assert declined.kind == "price_change_declined"
    assert "The agreed price stays 3,500 UAH." in declined.body
    assert [k for k in await kinds(client, customer) if k.startswith("price")] == [
        "price_change_declined",
        "price_change_proposed",
    ]


async def test_withdrawing_a_proposal_notifies_nobody(
    client, customer, provider, pushes: FakePushSender
):
    order = await create_order(client, customer, provider, creative=False)
    await register(client, customer, "customer-phone")
    url = f"/api/v1/orders/{order}/price-changes"
    proposed = await client.post(url, json={"price_uah": "3500"}, headers=provider)
    change = proposed.json()["price_changes"][0]["id"]

    await client.post(f"{url}/{change}/withdraw", headers=provider)

    assert [m.kind for m in pushes.to("customer-phone")] == ["price_change_proposed"]


async def test_a_push_failure_never_breaks_the_action(
    client, customer, provider, pushes: FakePushSender
):
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "provider-phone")
    pushes.error = RuntimeError("FCM is down")

    sent = await client.post(
        f"/api/v1/chats/{chat}/messages", json={"text": "Hi"}, headers=customer
    )
    order = await create_order(client, customer, provider, creative=False)
    proposed = await client.post(
        f"/api/v1/orders/{order}/price-changes", json={"price_uah": "3500"}, headers=customer
    )

    assert sent.status_code == 201
    assert proposed.status_code == 201
    assert "price_change_proposed" in await kinds(client, provider)


async def test_a_token_fcm_rejects_is_deleted_and_the_others_still_get_it(
    client, sessionmaker, customer, provider, pushes: FakePushSender
):
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "old-phone")
    await register(client, provider, "new-phone")
    pushes.invalid.add("old-phone")

    sent = await client.post(
        f"/api/v1/chats/{chat}/messages", json={"text": "Hi"}, headers=customer
    )

    assert sent.status_code == 201
    assert [m.kind for m in pushes.to("new-phone")] == ["chat_message"]
    assert set(await devices(sessionmaker)) == {"new-phone"}


# Pushes are sent after the response


class RecordingSender:
    """Appends ``push`` to a shared list of events, to see what came before it."""

    def __init__(self, events: list[str]) -> None:
        self.events = events

    async def send(self, token: str, message: push.PushMessage) -> push.PushResult:
        self.events.append("push")
        return push.PushResult.SENT


async def post_raw(app, path: str, body: dict, headers: dict, events: list[str]) -> None:
    """POST straight to the ASGI app, recording when the server would have the response;
    the httpx transport returns only once the whole app call is over."""
    content = json.dumps(body).encode()
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [
            (b"host", b"test"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(content)).encode()),
            *((name.lower().encode(), value.encode()) for name, value in headers.items()),
        ],
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }

    async def receive() -> dict:
        return {"type": "http.request", "body": content, "more_body": False}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            events.append(f"response {message['status']}")
        elif not message.get("more_body"):
            events.append("response sent")

    await app(scope, receive, send)


async def test_the_response_and_realtime_update_go_out_before_the_push(
    app, client, customer, provider, monkeypatch
):
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "provider-phone")
    events: list[str] = []
    push.use_push_sender(RecordingSender(events))

    async def realtime(*_args) -> None:
        events.append("realtime")

    monkeypatch.setattr(messages_api, "notify_chat", realtime)

    await post_raw(app, f"/api/v1/chats/{chat}/messages", {"text": "Hi"}, customer, events)

    assert events == ["response 201", "response sent", "realtime", "push"]


@pytest.mark.parametrize("status", [409, 500])
async def test_a_request_failing_after_it_queued_a_push_still_sends_it(
    app, client, customer, provider, monkeypatch, pushes: FakePushSender, status
):
    """The message was committed before the push was queued, so the push is right even if
    the request then rolls back and fails. An unhandled error's 500 does not wait for it."""
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "provider-phone")
    path = f"/api/v1/chats/{chat}/messages"
    events: list[str] = []
    push.use_push_sender(RecordingSender(events))
    queue = messages_api.push_message

    async def queue_then_fail(session, *args) -> None:
        await queue(session, *args)
        await session.rollback()
        raise HTTPException(409) if status == 409 else RuntimeError("broken after the commit")

    with monkeypatch.context() as patch:
        patch.setattr(messages_api, "push_message", queue_then_fail)
        if status == 409:
            await post_raw(app, path, {"text": "Hi"}, customer, events)
        else:
            # Starlette answers 500 and raises the error again for the server's log.
            with pytest.raises(RuntimeError, match="broken after the commit"):
                await post_raw(app, path, {"text": "Hi"}, customer, events)
        await push.drain()

    assert events == [f"response {status}", "response sent", "push"]
    # Nothing leaks into the next request.
    push.use_push_sender(pushes)
    assert (await client.post(path, json={"text": "Again"}, headers=customer)).status_code == 201
    assert [message.body for message in pushes.to("provider-phone")] == ["Again"]


async def test_a_database_failure_while_flushing_is_only_logged(
    client, customer, provider, pushes: FakePushSender
):
    chat = await start_chat(client, customer, provider)
    await register(client, provider, "provider-phone")

    def no_database():
        raise OSError("the database is gone")

    push.use_sessionmaker(no_database)
    sent = await client.post(
        f"/api/v1/chats/{chat}/messages", json={"text": "Hi"}, headers=customer
    )

    assert sent.status_code == 201
    assert pushes.sent == []


async def test_outside_a_request_the_push_is_sent_at_once(
    client, sessionmaker, provider, pushes: FakePushSender
):
    """As in the cron jobs: no middleware will flush a queue, so the caller's session is used."""
    await register(client, provider, "provider-phone")
    recipient = await account_id(client, provider)

    def unused():
        raise AssertionError("only queued pushes open a session of their own")

    push.use_sessionmaker(unused)
    async with sessionmaker() as session:
        await push.push_to_account(session, recipient, push.PushMessage("order_paid", "Paid", "."))

        assert [message.kind for message in pushes.to("provider-phone")] == ["order_paid"]


async def test_all_devices_are_sent_to_at_once(client, customer, provider, monkeypatch):
    chat = await start_chat(client, customer, provider)
    for token in ("phone", "tablet", "watch"):
        await register(client, provider, token)
    # Opens only when all three sends are waiting on it: one by one would never finish.
    together = asyncio.Barrier(3)
    sent: list[str] = []

    class Sender:
        async def send(self, token: str, message: push.PushMessage) -> push.PushResult:
            await together.wait()
            sent.append(token)
            return push.PushResult.SENT

    push.use_push_sender(Sender())
    monkeypatch.setattr(push, "PUSH_DEADLINE_SECONDS", 2.0)

    await client.post(f"/api/v1/chats/{chat}/messages", json={"text": "Hi"}, headers=customer)

    assert sorted(sent) == ["phone", "tablet", "watch"]


async def test_a_hanging_device_is_dropped_at_the_deadline(
    client, sessionmaker, customer, provider, monkeypatch
):
    assert push.PUSH_DEADLINE_SECONDS == 15
    chat = await start_chat(client, customer, provider)
    for token in ("hanging", "gone", "fine"):
        await register(client, provider, token)
    outcome: dict[str, str] = {}

    class Sender:
        async def send(self, token: str, message: push.PushMessage) -> push.PushResult:
            if token == "hanging":
                try:
                    await asyncio.Event().wait()
                except asyncio.CancelledError:
                    outcome[token] = "canceled"
                    raise
            outcome[token] = "answered"
            return push.PushResult.INVALID_TOKEN if token == "gone" else push.PushResult.SENT

    push.use_push_sender(Sender())
    monkeypatch.setattr(push, "PUSH_DEADLINE_SECONDS", 0.05)

    async with asyncio.timeout(5):
        sent = await client.post(
            f"/api/v1/chats/{chat}/messages", json={"text": "Hi"}, headers=customer
        )

    assert sent.status_code == 201
    assert outcome == {"hanging": "canceled", "gone": "answered", "fine": "answered"}
    # The answers that came in time still count; a timeout says nothing about the token.
    assert set(await devices(sessionmaker)) == {"hanging", "fine"}


# The FCM HTTP v1 sender


def service_account() -> dict:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return {
        "type": "service_account",
        "project_id": "adify-test",
        "private_key_id": "key-1",
        "private_key": pem,
        "client_email": "push@adify-test.iam.gserviceaccount.com",
        "client_id": "1",
        "token_uri": "https://oauth2.googleapis.com/token",
    }


def fcm_sender(answer: httpx.Response, requests: list[httpx.Request]) -> push.FcmPushSender:
    token_calls: list[httpx.Request] = []

    def token_endpoint(request: httpx.Request) -> httpx.Response:
        token_calls.append(request)
        return httpx.Response(
            200, json={"access_token": "ya29.test", "expires_in": 3600, "token_type": "Bearer"}
        )

    async def fcm(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return answer

    return push.FcmPushSender(
        service_account(),
        client=httpx.AsyncClient(transport=httpx.MockTransport(fcm)),
        token_client=httpx.Client(transport=httpx.MockTransport(token_endpoint)),
    )


def fcm_error(status: int, code: str, **detail) -> httpx.Response:
    details = [{"@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError", **detail}]
    return httpx.Response(
        status, json={"error": {"code": status, "status": code, "message": "x", "details": details}}
    )


async def test_the_fcm_sender_posts_the_v1_message_with_an_oauth_token():
    requests: list[httpx.Request] = []
    sender = fcm_sender(
        httpx.Response(200, json={"name": "projects/adify-test/messages/1"}), requests
    )
    message = push.PushMessage("chat_message", "Olena", "Hi", f"/chats/{uuid.UUID(int=7)}")

    assert await sender.send("device-token", message) == push.PushResult.SENT
    assert await sender.send("device-token", message) == push.PushResult.SENT

    first = requests[0]
    assert str(first.url) == "https://fcm.googleapis.com/v1/projects/adify-test/messages:send"
    assert first.headers["Authorization"] == "Bearer ya29.test"
    assert json.loads(first.content) == {"message": message.fcm_message("device-token")}


@pytest.mark.parametrize(
    ("answer", "result"),
    [
        (fcm_error(404, "NOT_FOUND", errorCode="UNREGISTERED"), push.PushResult.INVALID_TOKEN),
        (
            fcm_error(
                400,
                "INVALID_ARGUMENT",
                errorCode="INVALID_ARGUMENT",
                fieldViolations=[{"field": "message.token"}],
            ),
            push.PushResult.INVALID_TOKEN,
        ),
        (
            httpx.Response(
                400,
                json={
                    "error": {
                        "status": "INVALID_ARGUMENT",
                        "message": "The registration token is not a valid FCM registration token",
                    }
                },
            ),
            push.PushResult.INVALID_TOKEN,
        ),
        # A malformed message is our fault, not the device's: keep the token.
        (
            fcm_error(400, "INVALID_ARGUMENT", errorCode="INVALID_ARGUMENT"),
            push.PushResult.FAILED,
        ),
        (fcm_error(500, "INTERNAL", errorCode="INTERNAL"), push.PushResult.FAILED),
        (fcm_error(429, "RESOURCE_EXHAUSTED", errorCode="QUOTA_EXCEEDED"), push.PushResult.FAILED),
        (httpx.Response(401, text="no"), push.PushResult.FAILED),
        # A wrong project id or a disabled API is also a 404: keep the token.
        (httpx.Response(404, text="Not Found"), push.PushResult.FAILED),
        (fcm_error(404, "NOT_FOUND", errorCode="NOT_FOUND"), push.PushResult.FAILED),
    ],
)
async def test_fcm_answers_decide_whether_the_token_goes(answer, result):
    sender = fcm_sender(answer, [])

    assert await sender.send("t", push.PushMessage("order_paid", "Paid", "Paid.")) == result


async def test_an_unreachable_fcm_is_a_failure_not_an_error():
    async def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    sender = push.FcmPushSender(
        service_account(),
        client=httpx.AsyncClient(transport=httpx.MockTransport(down)),
        token_client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
    )

    assert await sender.send("t", push.PushMessage("order_paid", "Paid", "Paid.")) == (
        push.PushResult.FAILED
    )


def test_the_service_account_is_read_inline_or_from_a_file(tmp_path):
    info = {"project_id": "adify-test", "type": "service_account"}
    path = tmp_path / "firebase.json"
    path.write_text(json.dumps(info))

    assert push.load_service_account(json.dumps(info)) == info
    assert push.load_service_account(str(path)) == info
    with pytest.raises(ValueError):
        push.load_service_account("{}")


def test_without_a_service_account_pushes_are_only_logged(monkeypatch):
    monkeypatch.setattr(get_settings(), "fcm_service_account", SecretStr(""))
    push.use_push_sender(None)

    assert isinstance(push.get_push_sender(), push.LoggingPushSender)


def test_a_broken_service_account_turns_pushes_off_instead_of_failing(monkeypatch):
    monkeypatch.setattr(get_settings(), "fcm_service_account", SecretStr("/missing/key.json"))
    push.use_push_sender(None)

    assert isinstance(push.get_push_sender(), push.LoggingPushSender)


# T3: the 24-hour counter-evidence reminder


@pytest.fixture
async def disputed(client, mono, customer, provider) -> str:
    """An order in progress that the customer disputed; the provider answers it."""
    order = await create_order(client, customer, provider)
    await pay(client, mono, customer, order)
    assert (await client.post(f"/api/v1/orders/{order}/start", headers=provider)).is_success
    assert (await dispute(client, order, customer)).status_code == 201
    return order


async def set_deadline(
    sessionmaker, order: str, due: datetime, started: datetime | None = None
) -> None:
    async with sessionmaker() as session:
        await session.execute(
            update(OrderDispute)
            .where(OrderDispute.order_id == uuid.UUID(order))
            # By default the period started two days ago, so the reminder is worth sending.
            .values(
                evidence_due_at=due,
                created_at=started or datetime.now(UTC) - timedelta(days=2),
            )
        )
        await session.commit()


async def deadline(sessionmaker, order: str) -> datetime:
    async with sessionmaker() as session:
        due = await session.scalar(
            select(OrderDispute.evidence_due_at).where(OrderDispute.order_id == uuid.UUID(order))
        )
    assert due is not None
    return due if due.tzinfo else due.replace(tzinfo=UTC)


async def remind(monkeypatch, sessionmaker, now: datetime | None = None) -> int:
    monkeypatch.setattr(jobs, "get_sessionmaker", lambda: sessionmaker)
    return (await jobs.run(now, job="dispute-reminders")).dispute_reminders_sent


async def test_the_reminder_goes_once_to_who_can_answer(
    client, sessionmaker, monkeypatch, customer, provider, disputed, pushes: FakePushSender
):
    await register(client, customer, "customer-phone")
    await register(client, provider, "provider-phone")
    await set_deadline(sessionmaker, disputed, datetime.now(UTC) + timedelta(hours=20))

    assert await remind(monkeypatch, sessionmaker) == 1
    assert await remind(monkeypatch, sessionmaker) == 0

    [reminder] = pushes.to("provider-phone")
    assert reminder.kind == "dispute_evidence_reminder"
    assert "Kyiv time" in reminder.body
    message = reminder.fcm_message("provider-phone")
    assert message["android"] == {"notification": {"channel_id": "disputes"}}
    assert message["data"] == {"kind": "dispute_evidence_reminder", "link": f"/orders/{disputed}"}
    # The customer opened the dispute and cannot add evidence until a moderator asks.
    assert "dispute_evidence_reminder" not in [m.kind for m in pushes.to("customer-phone")]
    assert (await kinds(client, provider))[0] == "dispute_evidence_reminder"


async def test_past_and_far_deadlines_are_not_reminded(
    client, sessionmaker, monkeypatch, provider, disputed
):
    # Opening the dispute set a deadline 3 business days away.
    assert await remind(monkeypatch, sessionmaker) == 0
    await set_deadline(sessionmaker, disputed, datetime.now(UTC) + timedelta(hours=25))
    assert await remind(monkeypatch, sessionmaker) == 0
    await set_deadline(sessionmaker, disputed, datetime.now(UTC) - timedelta(minutes=1))
    assert await remind(monkeypatch, sessionmaker) == 0

    assert "dispute_evidence_reminder" not in await kinds(client, provider)


async def test_now_replays_a_later_moment(client, sessionmaker, monkeypatch, provider, disputed):
    due = await deadline(sessionmaker, disputed)

    assert await remind(monkeypatch, sessionmaker, due - timedelta(hours=25)) == 0
    assert await remind(monkeypatch, sessionmaker, due - timedelta(hours=2)) == 1
    assert await remind(monkeypatch, sessionmaker, due - timedelta(hours=1)) == 0


async def test_a_new_evidence_request_rearms_the_reminder_for_both(
    client, sessionmaker, monkeypatch, customer, provider, moderator, disputed
):
    first = await deadline(sessionmaker, disputed)
    assert await remind(monkeypatch, sessionmaker, first - timedelta(hours=3)) == 1
    await end_evidence_period(sessionmaker, disputed)

    asked = await ask_for_evidence(client, disputed, moderator, "Send the post statistics.")
    assert asked.status_code == 200, asked.text
    second = await deadline(sessionmaker, disputed)

    assert await remind(monkeypatch, sessionmaker, second - timedelta(hours=3)) == 2
    assert await remind(monkeypatch, sessionmaker, second - timedelta(hours=2)) == 0
    assert (await kinds(client, customer))[0] == "dispute_evidence_reminder"
    assert (await kinds(client, provider))[0] == "dispute_evidence_reminder"


async def test_a_decided_dispute_is_not_reminded(
    client, sessionmaker, monkeypatch, provider, moderator, disputed
):
    await save_iban(client, provider, IBAN)
    await end_evidence_period(sessionmaker, disputed)
    decided = await client.post(
        f"/api/v1/orders/{disputed}/dispute/resolve",
        json={"outcome": "full_release", "note": "The banner ran as agreed."},
        headers=moderator,
    )
    assert decided.status_code == 200, decided.text
    await set_deadline(sessionmaker, disputed, datetime.now(UTC) + timedelta(hours=5))

    assert await remind(monkeypatch, sessionmaker) == 0


async def test_overlapping_runs_remind_a_deadline_once(
    client, sessionmaker, monkeypatch, provider, disputed, pushes: FakePushSender
):
    """Another run claims the dispute after this one selected it: this one sends nothing."""
    await register(client, provider, "provider-phone")
    await set_deadline(sessionmaker, disputed, datetime.now(UTC) + timedelta(hours=20))
    claim = disputes.claim_reminder
    claims: list[bool] = []

    async def other_run_first(session, dispute_id, due) -> bool:
        async with sessionmaker() as other:
            claims.append(await claim(other, dispute_id, due))
        claims.append(await claim(session, dispute_id, due))
        return claims[-1]

    monkeypatch.setattr(disputes, "claim_reminder", other_run_first)

    assert await remind(monkeypatch, sessionmaker) == 0
    assert claims == [True, False]
    assert pushes.to("provider-phone") == []
    assert "dispute_evidence_reminder" not in await kinds(client, provider)


@pytest.mark.parametrize("period", [timedelta(hours=23), timedelta(hours=24)])
async def test_a_period_no_longer_than_the_window_is_never_reminded(
    sessionmaker, monkeypatch, disputed, period
):
    started = datetime.now(UTC)
    await set_deadline(sessionmaker, disputed, started + period, started)

    for hours in (1, 13, 22):
        assert await remind(monkeypatch, sessionmaker, started + timedelta(hours=hours)) == 0


async def test_a_period_that_just_started_is_reminded_later(sessionmaker, monkeypatch, disputed):
    started = datetime.now(UTC)
    await set_deadline(sessionmaker, disputed, started + timedelta(hours=26), started)

    assert await remind(monkeypatch, sessionmaker, started + timedelta(hours=3)) == 0
    assert await remind(monkeypatch, sessionmaker, started + timedelta(hours=11, minutes=59)) == 0
    assert await remind(monkeypatch, sessionmaker, started + timedelta(hours=12)) == 1


async def test_an_evidence_request_starts_the_period_anew(
    client, sessionmaker, monkeypatch, moderator, disputed
):
    await end_evidence_period(sessionmaker, disputed)
    asked = await ask_for_evidence(client, disputed, moderator, "Send the post statistics.")
    assert asked.status_code == 200, asked.text
    async with sessionmaker() as session:
        requested = await session.scalar(select(DisputeEvidenceRequest.created_at))
    requested = requested.replace(tzinfo=UTC)
    # The dispute itself is two days old; only the request is recent.
    await set_deadline(sessionmaker, disputed, requested + timedelta(hours=30))

    assert await remind(monkeypatch, sessionmaker, requested + timedelta(hours=8)) == 0
    assert await remind(monkeypatch, sessionmaker, requested + timedelta(hours=13)) == 2
