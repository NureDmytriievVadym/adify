"""Exercise the private HTTPS recovery deployment with synthetic data only."""

import asyncio
import hashlib
import json
import sys
import time
import traceback
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import psycopg
from adify_api.accounts.models import Account
from adify_api.chats.models import Chat
from adify_api.core.config import get_settings
from adify_api.core.db import get_sessionmaker
from adify_api.listings.models import Listing, ListingType
from adify_api.seed import DEFAULT_PASSWORD
from recovery_objects import BUCKET, LATE_KEY, MANIFEST, capture, keys, ready, restore, storage
from sqlalchemy import select

ORIGIN = "https://caddy"
CUSTOMER = "olena.marchenko@demo.adify.app"
PROVIDER = "digital.daily@demo.adify.app"
MONO = {"X-Token": "drill-mono"}
FILES = (b"synthetic SeaweedFS first attachment", b"synthetic SeaweedFS second attachment")


def require_isolated() -> None:
    settings = get_settings()
    assert settings.r2_endpoint_url == settings.mono_api_url == ORIGIN
    assert settings.r2_bucket == BUCKET and not settings.r2_legacy_bucket
    assert settings.mono_token == MONO["X-Token"]
    assert urlsplit(settings.database_url).hostname == "postgres"


def sql(statement: str, parameters: tuple = ()):
    url = get_settings().database_url.replace("postgresql+psycopg:", "postgresql:", 1)
    with psycopg.connect(url) as connection:
        result = connection.execute(statement, parameters)
        return result.fetchall() if result.description else []


def request(client, method, path, *, expected=200, **kwargs):
    response = client.request(method, path, **kwargs)
    if response.status_code != expected:
        raise RuntimeError(
            f"{method} {urlsplit(path).path} returned {response.status_code}; expected {expected}"
        )
    return response


def login(client, email):
    reply = request(
        client, "POST", "/api/v1/auth/sign-in", json={"email": email, "password": DEFAULT_PASSWORD}
    ).json()
    return {"Authorization": f"Bearer {reply['access_token']}"}


async def create_chat() -> str:
    async with get_sessionmaker()() as session:
        provider = await session.scalar(select(Account).where(Account.email == PROVIDER))
        customer = await session.scalar(select(Account).where(Account.email == CUSTOMER))
        listing = Listing(
            owner_id=provider.id,
            type=ListingType.OFFER,
            category="sponsored-articles",
            title="Synthetic recovery placement",
            description="Local recovery fixture",
            price=Decimal("100.00"),
        )
        session.add(listing)
        await session.flush()
        chat = Chat(listing_id=listing.id, customer_id=customer.id, provider_id=provider.id)
        session.add(chat)
        await session.flush()
        chat_id = str(chat.id)
        await session.commit()
        return chat_id


def invoice(client, invoice_id):
    return request(
        client,
        "GET",
        "/api/merchant/invoice/status",
        params={"invoiceId": invoice_id},
        headers=MONO,
    ).json()


def replay(client, invoice_id):
    return request(client, "POST", f"/mock-evidence/replay/{invoice_id}").json()["replayed"]


def financial_snapshot(client, orders):
    outcomes = []
    for order_id in orders:
        [(invoice_id, status, amount, charged)] = sql(
            "SELECT invoice_id, status, amount, charged_amount FROM payments WHERE order_id=%s",
            (order_id,),
        )
        actual = invoice(client, invoice_id)
        assert actual["reference"] == order_id and actual["ccy"] == 980
        assert actual["status"] == status and actual["amount"] == amount * 100
        assert actual["finalAmount"] == charged * 100
        refunds = sql(
            "SELECT id, status, amount FROM refunds WHERE order_id=%s ORDER BY id", (order_id,)
        )
        provider_refunds = actual.get("cancelList", [])
        assert len(provider_refunds) == len(refunds)
        for refund_id, refund_status, refund_amount in refunds:
            [match] = [item for item in provider_refunds if item["extRef"] == refund_id.hex]
            assert match["status"] == "success" and refund_status == "succeeded"
            assert match["ccy"] == 980 and match["amount"] == refund_amount * 100
        payouts = sql(
            "SELECT id, provider_id, amount, status FROM payouts WHERE order_id=%s ORDER BY id",
            (order_id,),
        )
        outcomes.append(
            {
                "invoice": invoice_id,
                "status": status,
                "charged": str(charged),
                "refunds": [[str(value) for value in row] for row in refunds],
                "payouts": [[str(value) for value in row] for row in payouts],
            }
        )
    assert len(outcomes[0]["payouts"]) == 1 and not outcomes[0]["refunds"]
    assert len(outcomes[1]["refunds"]) == 1 and not outcomes[1]["payouts"]
    return outcomes


def prepare(client):
    assert urlsplit(get_settings().database_url).path == "/adify"
    chat = asyncio.run(create_chat())
    user = login(client, CUSTOMER)
    provider = login(client, PROVIDER)
    orders = []
    for index in range(3):
        order = request(
            client,
            "POST",
            f"/api/v1/chats/{chat}/orders",
            headers=provider,
            expected=201,
            json={"details": "Synthetic financial recovery fixture", "price_uah": 100},
        ).json()["id"]
        orders.append(order)
        path = f"/api/v1/orders/{order}"
        page = request(client, "POST", f"{path}/payment", expected=201, headers=user).json()[
            "page_url"
        ]
        address = urlsplit(page)
        assert address.scheme == "https" and address.netloc == "caddy"
        invoice_id = Path(address.path).name
        request(
            client,
            "POST",
            address.path,
            expected=303,
            data={"action": "pay", "card": "4111111111111111"},
        )
        assert request(client, "GET", f"{path}/payment", headers=user).json()["status"] == "hold"
        if index == 0:
            for action, account in (("start", provider), ("review", provider), ("accept", user)):
                request(client, "POST", f"{path}/{action}", headers=account)
        elif index == 1:
            # Simulate a confirmed charge after an interrupted Start work.
            request(
                client,
                "POST",
                "/api/merchant/invoice/finalize",
                headers=MONO,
                json={"invoiceId": invoice_id, "amount": 10000},
            )
            request(client, "POST", f"{path}/cancel", headers=user)
            request(client, "POST", address.path, expected=303, data={"action": "refund_success"})
            request(client, "GET", path, headers=user)

    message = request(
        client,
        "POST",
        f"/api/v1/chats/{chat}/messages/with-attachments",
        expected=201,
        headers=user,
        data={"text": "Synthetic private files"},
        files=[
            ("files", (f"drill-{index}.txt", data, "text/plain"))
            for index, data in enumerate(FILES)
        ],
    ).json()
    object_keys = {
        row[0]
        for row in sql(
            "SELECT r2_key FROM chat_message_attachments WHERE message_id=%s", (message["id"],)
        )
    }
    assert len(object_keys) == len(FILES) and None not in object_keys
    capture(object_keys)
    sql(
        "CREATE TABLE drill_recovery_markers (name text PRIMARY KEY, "
        "accepted_at timestamptz NOT NULL DEFAULT clock_timestamp())"
    )
    [(point,)] = sql(
        "INSERT INTO drill_recovery_markers(name) VALUES ('paired-snapshot') "
        "RETURNING extract(epoch FROM accepted_at)"
    )
    MANIFEST.write_text(
        json.dumps(
            {
                "chat": chat,
                "orders": orders[:2],
                "late_order": orders[2],
                "late_invoice": invoice_id,
                "message": message["id"],
                "attachments": [row["id"] for row in message["attachments"]],
                "point": float(point),
                "outcomes": financial_snapshot(client, orders[:2]),
                "mutations": request(client, "GET", "/mock-evidence/counts").json(),
            }
        ),
        encoding="utf8",
    )
    return float(point)


def confirm_after_backup(client):
    state = json.loads(MANIFEST.read_text(encoding="utf8"))
    request(
        client,
        "POST",
        "/api/merchant/invoice/finalize",
        headers=MONO,
        json={"invoiceId": state["late_invoice"], "amount": 10000},
    )
    state["mutations"]["/api/merchant/invoice/finalize"] += 1
    assert request(client, "GET", "/mock-evidence/counts").json() == state["mutations"]
    MANIFEST.write_text(json.dumps(state), encoding="utf8")


def verify(client):
    state = json.loads(MANIFEST.read_text(encoding="utf8"))
    user = login(client, CUSTOMER)
    provider = login(client, PROVIDER)
    assert urlsplit(get_settings().database_url).path == "/adify_recovery_e2e"
    [(marker, accepted_at)] = sql(
        "SELECT name, extract(epoch FROM accepted_at) FROM drill_recovery_markers"
    )
    assert marker == "paired-snapshot" and float(accepted_at) == state["point"]
    chat = state["chat"]
    request(client, "GET", f"/api/v1/chats/{chat}", headers=user)
    messages = request(client, "GET", f"/api/v1/chats/{chat}/messages", headers=user).json()
    assert any(message["id"] == state["message"] for message in messages)
    recovered_keys = {
        row[0]
        for row in sql(
            "SELECT r2_key FROM chat_message_attachments WHERE message_id=%s", (state["message"],)
        )
    }
    assert keys(storage("recovery-store")) == recovered_keys and LATE_KEY not in recovered_keys
    for attachment, original in zip(state["attachments"], FILES, strict=True):
        path = f"/api/v1/chats/{chat}/attachments/{attachment}"
        request(client, "GET", path, expected=401)
        url = request(client, "GET", path, headers=provider).json()["url"]
        address = urlsplit(url)
        assert address.scheme == "https" and address.netloc == "caddy"
        # Avoid logging the signed URL if the check fails.
        result = request(client, "GET", url)
        assert hashlib.sha256(result.content).digest() == hashlib.sha256(original).digest()
    charged, refunded = state["orders"]
    for order_id, expected in ((charged, "done"), (refunded, "canceled")):
        assert (
            request(client, "GET", f"/api/v1/orders/{order_id}", headers=user).json()["status"]
            == expected
        )
    assert financial_snapshot(client, state["orders"]) == state["outcomes"]
    for operation in state["outcomes"]:
        assert replay(client, operation["invoice"]) == 3
    late_order = state["late_order"]
    late_invoice = state["late_invoice"]
    query = "SELECT status, charged_amount, invoice_id FROM payments WHERE order_id=%s"
    assert sql(query, (late_order,)) == [("hold", None, late_invoice)]
    confirmed = invoice(client, late_invoice)
    assert confirmed["reference"] == late_order and confirmed["ccy"] == 980
    assert confirmed["status"] == "success"
    assert confirmed["amount"] == confirmed["finalAmount"] == 10000
    assert replay(client, late_invoice) == 3
    assert sql(query, (late_order,)) == [("success", 100, late_invoice)]
    request(client, "POST", f"/api/v1/orders/{late_order}/start", headers=provider)
    for order, action, account in (
        (late_order, "start", provider),
        (charged, "start", provider),
        (charged, "accept", user),
        (refunded, "cancel", user),
        (charged, "payment", user),
    ):
        request(client, "POST", f"/api/v1/orders/{order}/{action}", headers=account, expected=409)
    assert financial_snapshot(client, state["orders"]) == state["outcomes"]
    assert request(client, "GET", "/mock-evidence/counts").json() == state["mutations"]
    return {
        "external_files": len(recovered_keys),
        "charges": 3,
        "refunds": 1,
        "scheduled_payout_records": 1,
        "signed_replays": 9,
        "post_snapshot_charge_reconciled": True,
    }


def main():
    require_isolated()
    mode = sys.argv[1]
    if mode == "ready":
        return int(not ready(sys.argv[2]))
    if mode == "restore":
        for _ in range(30):
            if ready("recovery-store"):
                break
            time.sleep(2)
        else:
            raise RuntimeError("The recovery SeaweedFS bucket did not become ready")
        assert restore() == len(FILES)
    if mode == "late":
        storage("object-store").put_object(
            Bucket=BUCKET, Key=LATE_KEY, Body=b"post-snapshot synthetic marker"
        )
        sql("INSERT INTO drill_recovery_markers(name) VALUES ('after-snapshot')")
    with httpx.Client(base_url=ORIGIN, timeout=12) as client:
        if mode == "late":
            confirm_after_backup(client)
        if mode == "prepare":
            print(prepare(client))
        if mode == "verify":
            print(json.dumps(verify(client)))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        # Avoid dumping request payloads, credentials and signed URLs.
        print(str(error) if type(error) is RuntimeError else type(error).__name__, file=sys.stderr)
        frame = traceback.extract_tb(error.__traceback__)[-1]
        print(f"{Path(frame.filename).name}:{frame.lineno}", file=sys.stderr)
        sys.exit(1)
