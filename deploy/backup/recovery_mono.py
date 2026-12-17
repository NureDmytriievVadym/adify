"""Record and replay signed callbacks from the existing Mono mock for the drill."""

import json
from collections import Counter

import httpx
from adify_api.dev.mono_mock import create_app
from fastapi import HTTPException

callbacks: dict[str, list[tuple[str, bytes, str]]] = {}
mutations: Counter[str] = Counter()
transport = httpx.AsyncHTTPTransport()


class Capture(httpx.AsyncBaseTransport):
    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        body = await request.aread()
        invoice = json.loads(body)["invoiceId"]
        assert str(request.url) == "https://caddy/api/v1/payments/mono/webhook"
        callbacks.setdefault(invoice, []).append(
            (str(request.url), body, request.headers["X-Sign"])
        )
        return await transport.handle_async_request(request)


app = create_app(webhook_transport=Capture())


@app.middleware("http")
async def count_mutations(request, call_next):
    if request.method == "POST" and request.url.path.startswith(("/api/merchant/", "/pay/")):
        mutations[
            request.url.path.rsplit("/", 1)[0]
            if request.url.path.startswith("/pay/")
            else request.url.path
        ] += 1
    return await call_next(request)


@app.get("/mock-evidence/counts")
async def counts():
    return dict(mutations)


@app.post("/mock-evidence/replay/{invoice}")
async def replay(invoice: str):
    history = callbacks.get(invoice, [])
    if len(history) < 2:
        raise HTTPException(409, "Missing signed event history")
    # Re-deliver the latest event twice, then an older signed event.
    async with httpx.AsyncClient() as client:
        for url, body, signature in (history[-1], history[-1], history[0]):
            response = await client.post(url, content=body, headers={"X-Sign": signature})
            response.raise_for_status()
    return {"replayed": 3}
