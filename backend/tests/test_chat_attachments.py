import pytest
from test_chats import OFFER, sign_up

from adify_api.chats.attachments import MAX_FILE_BYTES, MAX_FILES
from adify_api.core.malware import EICAR

pytestmark = pytest.mark.anyio


async def test_chat_attachments_are_private_atomic_and_downloadable(client, sessionmaker):
    customer = await sign_up(
        client, sessionmaker, "customer", "files.customer@example.com", "+380671100001"
    )
    provider = await sign_up(
        client, sessionmaker, "provider", "files.provider@example.com", "+380671100002"
    )
    stranger = await sign_up(
        client, sessionmaker, "customer", "files.stranger@example.com", "+380671100003"
    )
    listing = await client.post("/api/v1/listings/offers", headers=provider, json=OFFER)
    chat_start = f"/api/v1/listings/{listing.json()['id']}/chats"
    chat = await client.post(chat_start, headers=customer)
    path = f"/api/v1/chats/{chat.json()['id']}"
    upload_path = f"{path}/messages/with-attachments"
    png = b"\x89PNG\r\n\x1a\n" + b"example"
    files = [
        ("files", ("picture.png", png, "application/octet-stream")),
        ("files", ("notes.txt", b"A document", "text/html")),
    ]
    assert (await client.post(upload_path, headers=stranger, files=files)).status_code == 403
    for invalid, expected in [
        ([("files", ("empty.txt", b""))], 422),
        ([("files", ("malware.txt", EICAR))], 422),
        ([("files", ("oversize.bin", b"a" * (MAX_FILE_BYTES + 1)))], 413),
        ([("files", ("extra.txt", b"example"))] * (MAX_FILES + 1), 422),
    ]:
        rejected = await client.post(upload_path, headers=customer, files=files[:1] + invalid)
        assert rejected.status_code == expected, rejected.text
    assert (await client.get(f"{path}/messages", headers=provider)).json() == []

    sent = await client.post(upload_path, headers=customer, files=files)
    assert sent.status_code == 201, sent.text
    message = sent.json()
    assert message["text"] == ""
    first, second = message["attachments"]
    assert (first["filename"], first["content_type"], first["size"]) == (
        "picture.png",
        "image/png",
        len(png),
    )
    assert second["content_type"] == "application/octet-stream"
    received = {**message, "unread": True}
    assert (await client.get(f"{path}/messages", headers=provider)).json() == [received]
    assert (await client.get(path, headers=provider)).json()["messages"] == [received]
    assert (await client.get(f"{path}/messages", headers=stranger)).status_code == 403

    download_path = f"{path}/attachments/{first['id']}"
    assert (await client.get(download_path)).status_code == 401
    assert (await client.get(download_path, headers=stranger)).status_code == 403
    downloaded = await client.get(download_path, headers=provider)
    assert downloaded.content == png
    assert downloaded.headers["content-type"] == "image/png"
    assert downloaded.headers["content-disposition"].startswith("attachment;")
    assert downloaded.headers["cache-control"] == "private, no-store"

    with_caption = await client.post(
        upload_path, headers=customer, files=files[:1], data={"text": "  Image caption  "}
    )
    assert with_caption.status_code == 201
    assert with_caption.json()["text"] == "Image caption"

    other_chat = await client.post(chat_start, headers=stranger)
    other_path = f"/api/v1/chats/{other_chat.json()['id']}/attachments/{first['id']}"
    assert (await client.get(other_path, headers=provider)).status_code == 404
