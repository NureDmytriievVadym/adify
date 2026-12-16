"""FR-120, FR-121, FR-123 (ADY-055): the customer uploads a creative and gets a report.

Only a creative that passes every check is stored; a rejected upload changes nothing.
Replacing creatives after work has started needs both parties' agreement
(ADY-064, ``creative_replacement``), which validates its proposals the same way.
"""

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.categories.presets import PlacementPreset
from adify_api.core import malware, private_files, storage
from adify_api.core.config import get_settings
from adify_api.orders import creative_checks
from adify_api.orders.creative_checks import Check, Inspection
from adify_api.orders.creatives import UPLOAD_STATES
from adify_api.orders.models import CreativeReplacement, Order, OrderCreative
from adify_api.orders.service import OrderError
from adify_api.validation_rules.service import load_rules

CREATIVE_LIMIT = 10
# Longer texts are refused outright, before any check runs.
TEXT_INPUT_LIMIT = 20_000


def order_preset(order: Order) -> PlacementPreset | None:
    return PlacementPreset.from_stored(order.requirements.get("preset"))


def size_limit(order: Order) -> int:
    """The largest file this order accepts, in bytes."""
    preset = order_preset(order)
    if preset and preset.max_file_size_kb:
        return preset.max_file_size_kb * 1024
    return get_settings().max_creative_bytes


@dataclass
class Candidate:
    """An upload before its checks: the cleaned file name, the bytes, and the text."""

    filename: str | None
    data: bytes | None
    text: str


def candidate(file: tuple[str, bytes] | None, text: str | None) -> Candidate:
    """Refuses uploads with nothing usable in them before any check runs."""
    text = (text or "").strip()
    if len(text) > TEXT_INPUT_LIMIT:
        raise OrderError(
            422, "creative_text_too_long", f"Keep the text within {TEXT_INPUT_LIMIT:,} characters."
        )
    if file is None and not text:
        raise OrderError(422, "creative_empty", "Add a file, a text, or both.")
    filename, data = (storage.clean_filename(file[0]), file[1]) if file else (None, None)
    if data is not None and not data:
        raise OrderError(422, "creative_file_empty", "The file is empty.")
    return Candidate(filename, data, text)


async def inspect(session: AsyncSession, order: Order, upload: Candidate) -> Inspection:
    """FR-121: the malware scan and every check against the order's requirements snapshot."""
    if upload.data is not None:
        try:
            signature = await malware.scan(upload.data)
        except malware.ScanError:
            raise OrderError(
                503,
                "malware_scan_unavailable",
                "The malware scanner is unavailable. Try the upload again later.",
            ) from None
        if signature:
            return Inspection([Check("malware", "Malware scan", False, signature, "clean")])

    inspection = creative_checks.inspect(
        data=upload.data,
        filename=upload.filename,
        text=upload.text,
        category=order.requirements["category"],
        preset=order_preset(order),
        size_limit=size_limit(order),
        rules=await load_rules(session),
    )
    if upload.data is not None:
        scan = Check("malware", "Malware scan", True, "clean", "clean")
        inspection.checks.insert(0, scan)
    return inspection


def content(upload: Candidate, inspection: Inspection) -> dict[str, Any]:
    """The stored fields of a creative that passed (``CreativeContent``)."""
    data = upload.data
    return {
        "text": upload.text or None,
        "filename": upload.filename,
        "content_type": inspection.content_type,
        "size": len(data) if data is not None else None,
        "checksum": hashlib.sha256(data if data is not None else upload.text.encode()).hexdigest(),
        "width": inspection.width,
        "height": inspection.height,
        "duration_seconds": inspection.duration_seconds,
        "report": [vars(check) for check in inspection.checks],
    }


async def store(
    session: AsyncSession,
    row: OrderCreative | CreativeReplacement,
    data: bytes | None,
    add: Callable[[], None],
) -> None:
    """Save the bytes before committing their metadata."""
    saved = []
    if data is not None:
        row.r2_key = await private_files.save(
            row.id, data, row.filename or "attachment", row.content_type
        )
        saved.append((row.id, row.r2_key))
    try:
        add()
        await session.flush()
    except Exception:
        await session.rollback()
        await private_files.discard(saved)
        raise
    # If the acknowledgement is lost, PostgreSQL may already reference the object.
    await session.commit()


async def upload_creative(
    session: AsyncSession,
    order: Order,
    account: Account,
    file: tuple[str, bytes] | None,
    text: str | None,
) -> Inspection:
    """Validate the upload against the order's snapshot and store it if it passes."""
    if account.id != order.customer_id:
        raise OrderError(403, "not_order_customer", "Only the customer can upload creatives.")
    # Serialized with other uploads and with the provider starting work.
    await session.refresh(order, with_for_update=True)
    if order.status not in UPLOAD_STATES:
        raise OrderError(
            409,
            "creative_upload_closed",
            "Creatives can be uploaded only before the provider starts work.",
        )
    if len(order.creatives) >= CREATIVE_LIMIT:
        raise OrderError(
            409, "too_many_creatives", f"An order can have at most {CREATIVE_LIMIT} creatives."
        )
    upload = candidate(file, text)
    inspection = await inspect(session, order, upload)
    if not inspection.passed:
        return inspection

    creative = OrderCreative(
        id=uuid.uuid4(),
        order_id=order.id,
        version=len(order.creatives) + 1,
        created_at=datetime.now(UTC),
        **content(upload, inspection),
    )
    await store(session, creative, upload.data, lambda: order.creatives.append(creative))
    return inspection


def creative_file(order: Order, creative_id: uuid.UUID) -> OrderCreative:
    creative = next((item for item in order.creatives if item.id == creative_id), None)
    if creative is None or creative.filename is None:
        raise OrderError(404, "creative_not_found", "This creative could not be found.")
    return creative
