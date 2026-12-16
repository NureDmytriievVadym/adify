import asyncio
import os
from io import BytesIO
from unittest.mock import Mock
from urllib.parse import parse_qsl, urlencode, urlsplit
from uuid import uuid4

import pytest
from httpx import AsyncClient
from sqlalchemy import update
from test_order_creatives import customer as creative_customer
from test_order_creatives import image, make_order, sign_up, upload
from test_order_creatives import order as creative_order
from test_order_creatives import provider as creative_provider

from adify_api.accounts.models import Account, AccountRole
from adify_api.api.v1.file_downloads import SIGNED_DOWNLOAD_TYPE
from adify_api.core import private_files
from adify_api.core.config import get_settings

pytestmark = pytest.mark.anyio
customer = creative_customer
provider = creative_provider
order = creative_order


async def test_switching_s3_store_keeps_previous_objects_and_writes_to_current_store(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "r2_bucket", "current")
    monkeypatch.setattr(settings, "r2_legacy_bucket", "previous")
    monkeypatch.setattr(settings, "r2_endpoint_url", "https://current.example.invalid")
    monkeypatch.setattr(settings, "r2_legacy_endpoint_url", "https://previous.example.invalid")
    current, previous = Mock(), Mock()
    previous.generate_presigned_url.return_value = "previous-link"
    current.generate_presigned_url.return_value = "current-link"
    previous.get_object.return_value = {"Body": BytesIO(b"old file")}
    stores = {settings.r2_endpoint_url: current, settings.r2_legacy_endpoint_url: previous}
    monkeypatch.setattr(private_files, "_client", lambda endpoint, *_keys: stores[endpoint])

    old_id, new_id = uuid4(), uuid4()
    old_key = f"private/{old_id}"
    assert await private_files.read(old_id, old_key) == b"old file"
    previous.get_object.assert_called_once_with(Bucket="previous", Key=old_key)
    assert private_files.signed_url(old_key) == "previous-link"
    assert previous.generate_presigned_url.call_args.kwargs["Params"]["Bucket"] == "previous"

    new_key = await private_files.save(new_id, b"new file", "example.txt", "text/plain")
    assert new_key == f"r2/{new_id}"
    assert current.put_object.call_args.kwargs["Bucket"] == "current"
    assert current.put_object.call_args.kwargs["Key"] == new_key
    assert private_files.signed_url(new_key) == "current-link"
    assert current.generate_presigned_url.call_args.kwargs["Params"]["Bucket"] == "current"
    previous.put_object.assert_not_called()


async def test_creative_signing_requires_access_and_keeps_legacy_files(
    client, sessionmaker, customer, provider, order, monkeypatch
):
    data = image()
    legacy = await upload(client, order, customer, data)
    assert legacy.status_code == 200
    legacy_path = legacy.json()["order"]["creatives"][-1]["url"]
    outsider = await sign_up(
        client, sessionmaker, "customer", "outsider@example.com", "+380673333333"
    )
    other_order = await make_order(client, outsider, provider)

    s3 = Mock()
    signed_url = "https://s3.example.invalid/signed-object"
    s3.generate_presigned_url.return_value = signed_url
    settings = get_settings()
    monkeypatch.setattr(settings, "r2_bucket", "test-private")
    monkeypatch.setattr(settings, "r2_signed_url_ttl_seconds", 42)
    monkeypatch.setattr(private_files, "_r2", lambda **_kwargs: s3)
    uploaded = await upload(client, order, customer, data, filename="protected.png")
    assert uploaded.status_code == 200
    record = uploaded.json()["order"]["creatives"][-1]
    key = f"private/{record['id']}"
    assert s3.put_object.call_args.kwargs == {
        "Bucket": "test-private",
        "Key": key,
        "Body": data,
        "ContentType": "image/png",
        "ContentDisposition": "attachment; filename*=UTF-8''protected.png",
        "CacheControl": "private, no-store",
    }

    for path, headers, status in (
        (record["url"], {}, 401),
        (record["url"], outsider, 403),
        (record["url"].replace(order["id"], other_order["id"]), outsider, 404),
    ):
        denied = await client.get(path, headers=headers)
        assert denied.status_code == status
        assert set(denied.json()) == {"detail"}
        assert key not in denied.text
    s3.generate_presigned_url.assert_not_called()

    legacy_download = await client.get(legacy_path, headers=provider)
    assert legacy_download.content == data
    s3.generate_presigned_url.assert_not_called()
    download = await client.get(record["url"], headers=provider)
    assert download.status_code == 200
    assert download.headers["content-type"] == SIGNED_DOWNLOAD_TYPE
    assert download.headers["cache-control"] == "private, no-store"
    assert download.json() == {"url": signed_url}
    s3.generate_presigned_url.assert_called_once_with(
        "get_object", Params={"Bucket": "test-private", "Key": key}, ExpiresIn=42
    )


async def test_moderator_can_sign_only_attachments_in_the_reported_chat(
    client, sessionmaker, customer, provider, order, monkeypatch
):
    staff_email = "staff@example.com"
    moderator = await sign_up(client, sessionmaker, "customer", staff_email, "+380673333333")
    async with sessionmaker() as session:
        await session.execute(
            update(Account).where(Account.email == staff_email).values(role=AccountRole.MODERATOR)
        )
        await session.commit()

    s3 = Mock()
    signed_url = "https://s3.example.invalid/signed-attachment"
    s3.generate_presigned_url.return_value = signed_url
    monkeypatch.setattr(get_settings(), "r2_bucket", "test-private")
    monkeypatch.setattr(private_files, "_r2", lambda **_kwargs: s3)
    other_order = await make_order(client, customer, provider)
    messages = []
    for chat_id in (order["chat_id"], other_order["chat_id"]):
        sent = await client.post(
            f"/api/v1/chats/{chat_id}/messages/with-attachments",
            headers=provider,
            files=[("files", ("attachment.png", image()))],
        )
        assert sent.status_code == 201
        messages.append(sent.json())
    report = await client.post(
        "/api/v1/reports",
        headers=customer,
        json={
            "target_type": "message",
            "target_id": messages[0]["id"],
            "reason": "other",
            "description": "Review this attachment.",
        },
    )
    assert report.status_code == 201
    base = f"/api/v1/moderation/reports/{report.json()['id']}/chat/attachments"
    attachment_id = messages[0]["attachments"][0]["id"]
    other_attachment_id = messages[1]["attachments"][0]["id"]
    assert (await client.get(f"{base}/{attachment_id}", headers=customer)).status_code == 403
    assert (await client.get(f"{base}/{other_attachment_id}", headers=moderator)).status_code == 404
    s3.generate_presigned_url.assert_not_called()

    signed = await client.get(f"{base}/{attachment_id}", headers=moderator)
    assert signed.status_code == 200
    assert signed.json() == {"url": signed_url}
    assert s3.generate_presigned_url.call_args.kwargs["Params"]["Key"] == f"private/{attachment_id}"


@pytest.mark.skipif(os.getenv("ADIFY_TEST_R2") != "1", reason="requires the isolated S3 bucket")
async def test_object_store_rejects_unsigned_modified_and_expired_urls(
    client, customer, provider, order, monkeypatch
):
    settings = get_settings()
    monkeypatch.setattr(settings, "r2_bucket", os.environ["ADIFY_R2_BUCKET"])
    monkeypatch.setattr(settings, "r2_signed_url_ttl_seconds", 4)
    data = image()
    uploaded = await upload(client, order, customer, data)
    assert uploaded.status_code == 200
    record = uploaded.json()["order"]["creatives"][-1]
    try:
        signed = await client.get(record["url"], headers=provider)
        assert signed.status_code == 200
        url = urlsplit(signed.json()["url"])
        params = dict(parse_qsl(url.query))
        assert params["X-Amz-Expires"] == "4"
        signature = params["X-Amz-Signature"]
        params["X-Amz-Signature"] = ("0" if signature[0] != "0" else "1") + signature[1:]
        async with AsyncClient() as storage:
            downloaded = await storage.get(url.geturl())
            assert (downloaded.status_code, downloaded.content) == (200, data)
            assert downloaded.headers["cache-control"] == "private, no-store"
            unsigned = await storage.get(url._replace(query="").geturl())
            # Cloudflare reports a missing signature as InvalidArgument on its S3 endpoint.
            assert unsigned.status_code == 403 or (
                unsigned.status_code == 400 and "<Code>InvalidArgument</Code>" in unsigned.text
            )
            tampered = url._replace(query=urlencode(params)).geturl()
            assert (await storage.get(tampered)).status_code == 403
            await asyncio.sleep(5)
            assert (await storage.get(url.geturl())).status_code == 403
    finally:
        await asyncio.to_thread(
            private_files._r2().delete_object,
            Bucket=settings.r2_bucket,
            Key=f"private/{record['id']}",
        )
