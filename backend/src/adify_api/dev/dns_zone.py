"""Development-only DNS zone for website verification (ADY-042, SW-007).

Docker Compose runs it as ``dns-zone`` and sends the backend's lookups for ``.example`` and
``.test`` here (``ADIFY_DNS_TEST_NAMESERVER``), so the verification flow can be shown without
owning a real domain. It answers DNS over UDP with the TXT records published on its web page
or through ``/api/records``; a name without records is NXDOMAIN, and names outside the two
reserved zones are refused. Records live in memory until a restart.
"""

import asyncio
import html
import os
from contextlib import asynccontextmanager

import dns.flags
import dns.message
import dns.rcode
import dns.rdatatype
import dns.rrset
from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel

ZONES = ("example", "test")


def in_zone(name: str) -> bool:
    return any(name == zone or name.endswith(f".{zone}") for zone in ZONES)


def clean_name(name: str) -> str:
    return name.strip().rstrip(".").lower()


def _character_strings(value: str) -> str:
    """One TXT value as quoted strings of at most 255 bytes, as the wire format requires."""
    data = value.encode()
    chunks = [data[i : i + 255] for i in range(0, len(data), 255)] or [b""]
    return " ".join(
        '"' + chunk.decode(errors="replace").replace("\\", "\\\\").replace('"', '\\"') + '"'
        for chunk in chunks
    )


def answer(records: dict[str, list[str]], wire: bytes) -> bytes | None:
    try:
        query = dns.message.from_wire(wire)
    except Exception:
        return None
    response = dns.message.make_response(query)
    response.flags |= dns.flags.AA
    if len(query.question) != 1:
        response.set_rcode(dns.rcode.FORMERR)
        return response.to_wire()
    question = query.question[0]
    name = clean_name(question.name.to_text())
    if not in_zone(name):
        response.set_rcode(dns.rcode.REFUSED)
    elif not records.get(name):
        response.set_rcode(dns.rcode.NXDOMAIN)
    elif question.rdtype in (dns.rdatatype.TXT, dns.rdatatype.ANY):
        response.answer.append(
            dns.rrset.from_text_list(
                question.name, 60, "IN", "TXT", [_character_strings(v) for v in records[name]]
            )
        )
    return response.to_wire()


class ZoneProtocol(asyncio.DatagramProtocol):
    def __init__(self, records: dict[str, list[str]]) -> None:
        self.records = records
        self.transport: asyncio.DatagramTransport | None = None

    def connection_made(self, transport) -> None:
        self.transport = transport

    def datagram_received(self, data: bytes, addr) -> None:
        reply = answer(self.records, data)
        if reply is not None and self.transport is not None:
            self.transport.sendto(reply, addr)


async def serve_dns(
    records: dict[str, list[str]], host: str, port: int
) -> asyncio.DatagramTransport:
    transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
        lambda: ZoneProtocol(records), local_addr=(host, port)
    )
    return transport


class RecordIn(BaseModel):
    name: str
    value: str


def create_app(dns_port: int | None = None) -> FastAPI:
    records: dict[str, list[str]] = {}
    port = dns_port if dns_port is not None else int(os.environ.get("DNS_ZONE_PORT", "5353"))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        transport = await serve_dns(records, "0.0.0.0", port) if port else None
        yield
        if transport is not None:
            transport.close()

    app = FastAPI(title="Development DNS zone", docs_url=None, redoc_url=None, lifespan=lifespan)
    app.state.records = records

    def publish(name: str, value: str) -> str:
        name = clean_name(name)
        if not in_zone(name):
            raise HTTPException(422, detail="Only names under .example and .test are served.")
        values = records.setdefault(name, [])
        if value.strip() and value.strip() not in values:
            values.append(value.strip())
        return name

    def remove(name: str, value: str | None) -> None:
        name = clean_name(name)
        if value is None:
            records.pop(name, None)
            return
        records[name] = [item for item in records.get(name, []) if item != value]
        if not records[name]:
            del records[name]

    @app.get("/", response_class=HTMLResponse)
    async def zone_page() -> HTMLResponse:
        rows = "".join(
            f"""<tr><td>{html.escape(name)}</td><td><code>{html.escape(value)}</code></td>
<td><form method="post" action="/records/delete"><input type="hidden" name="name"
value="{html.escape(name)}"><input type="hidden" name="value" value="{html.escape(value)}">
<button class="remove">Remove</button></form></td></tr>"""
            for name, values in sorted(records.items())
            for value in values
        )
        table = (
            f"<table><tr><th>Name</th><th>TXT value</th><th></th></tr>{rows}</table>"
            if rows
            else "<p>No records yet: every name answers NXDOMAIN.</p>"
        )
        return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Test DNS zone (development)</title><style>
body{{font-family:system-ui,sans-serif;background:#f4f1ec;margin:0;padding:24px 16px}}
main{{max-width:760px;margin:40px auto;background:#fff;border-radius:16px;padding:24px}}
.mock{{background:#fff3cd;padding:8px 12px;border-radius:8px;font-size:14px}}
label{{display:block;margin:16px 0 4px;font-size:14px}}
input{{width:100%;box-sizing:border-box;padding:10px;font-size:16px}}
button{{margin-top:12px;padding:10px 16px;font-size:15px;border:0;border-radius:8px;
background:#111;color:#fff;cursor:pointer}}.remove{{margin:0;background:#e5e5e5;color:#111}}
table{{width:100%;border-collapse:collapse;margin-top:16px}}
td,th{{text-align:left;padding:8px;border-bottom:1px solid #eee;vertical-align:middle}}
code{{word-break:break-all}}
</style></head><body><main>
<p class="mock">Development DNS for .example and .test only. Real domains are not affected.</p>
<h1>Test DNS zone</h1>
<form method="post" action="/records">
<label for="name">Name</label><input id="name" name="name" placeholder="test.example" required>
<label for="value">TXT value</label>
<input id="value" name="value" placeholder="adify-site-verification=…" required>
<button>Publish the TXT record</button></form>
{table}
</main></body></html>""")

    @app.post("/records")
    async def publish_form(name: str = Form(), value: str = Form()) -> RedirectResponse:
        publish(name, value)
        return RedirectResponse("/", status_code=303)

    @app.post("/records/delete")
    async def remove_form(name: str = Form(), value: str = Form()) -> RedirectResponse:
        remove(name, value)
        return RedirectResponse("/", status_code=303)

    @app.get("/api/records")
    async def list_records() -> dict[str, list[str]]:
        return records

    @app.post("/api/records", status_code=201)
    async def publish_json(record: RecordIn) -> dict[str, list[str]]:
        name = publish(record.name, record.value)
        return {name: records.get(name, [])}

    @app.delete("/api/records/{name}", status_code=204)
    async def remove_json(name: str) -> None:
        remove(name, None)

    return app


app = create_app()
