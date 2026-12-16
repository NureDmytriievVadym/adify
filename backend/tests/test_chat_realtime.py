import asyncio
import json
import socket

import pytest
import uvicorn
from test_orders import OFFER, sign_up
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

pytestmark = pytest.mark.anyio


async def authorize(socket, chat_id, headers):
    assert (await socket.recv()).startswith("0")  # Engine.IO handshake.
    token = headers["Authorization"].removeprefix("Bearer ")
    await socket.send("40" + json.dumps({"token": token, "chat_id": chat_id}))
    return await socket.recv()


async def test_only_chat_participants_receive_message_updates(
    client, app, sessionmaker, monkeypatch
):
    monkeypatch.setattr("adify_api.chats.realtime.get_sessionmaker", lambda: sessionmaker)
    provider = await sign_up(client, sessionmaker, "provider", "p@example.com", "+380671000001")
    customer = await sign_up(client, sessionmaker, "customer", "c@example.com", "+380671000002")
    outsider = await sign_up(client, sessionmaker, "customer", "o@example.com", "+380671000003")
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    assert listing.status_code == 201
    chat = await client.post(f"/api/v1/listings/{listing.json()['id']}/chats", headers=customer)
    assert chat.status_code == 201
    chat_id = chat.json()["id"]

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        url = f"ws://127.0.0.1:{port}/socket.io/?EIO=4&transport=websocket"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", lifespan="off"))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            async with asyncio.timeout(10):
                while not server.started:
                    await asyncio.sleep(0.01)
                with pytest.raises(InvalidStatus) as origin_error:
                    async with connect(url, origin="https://other.example.test"):
                        pytest.fail("An unlisted origin opened a WebSocket")
                assert origin_error.value.response.status_code == 403

                async with (
                    connect(url) as recipient,
                    connect(url) as other,
                    connect(url) as anonymous,
                ):
                    assert (await authorize(recipient, chat_id, customer)).startswith("40")
                    assert (await authorize(other, chat_id, outsider)).startswith("44")
                    assert (await anonymous.recv()).startswith("0")
                    await anonymous.send("40")
                    assert (await anonymous.recv()).startswith("44")

                    path = f"/api/v1/chats/{chat_id}/messages"
                    sent = await client.post(path, headers=provider, json={"text": "Live message"})
                    assert sent.status_code == 201
                    event = await recipient.recv()
                    assert event.startswith("42")
                    assert json.loads(event[2:]) == ["chat_changed"]
                    messages = await client.get(path, headers=customer)
                    assert messages.json()[0]["id"] == sent.json()["id"]
                    assert (await client.get(path, headers=outsider)).status_code == 403
        finally:
            server.should_exit = True
            await task
