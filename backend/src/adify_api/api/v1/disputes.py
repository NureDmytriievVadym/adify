import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.api.v1.orders import ERRORS, http_error
from adify_api.api.v1.sanctions import ModerationStaff
from adify_api.auth.dependencies import CurrentAccount, VerifiedAccount
from adify_api.core.config import get_settings
from adify_api.core.db import get_session
from adify_api.listings.schemas import OwnerResponse
from adify_api.orders import disputes, service
from adify_api.orders.dispute_models import OrderDispute
from adify_api.orders.errors import OrderError
from adify_api.orders.models import OrderStatus
from adify_api.orders.schemas import EvidenceFileResponse
from adify_api.payments.mono import MonoClient, get_mono
from adify_api.payments.schemas import RefundResponse

router = APIRouter(tags=["Disputes"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
MonoDep = Annotated[MonoClient | None, Depends(get_mono)]


class DisputeResponse(BaseModel):
    id: uuid.UUID
    opened_by: OwnerResponse
    explanation: str
    files: list[EvidenceFileResponse]
    created_at: datetime
    # FR-054 (ADY-029): when a moderator decided and why; the outcome is on the order.
    resolved_at: datetime | None
    resolution_note: str | None

    @field_validator("created_at", "resolved_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        # SQLite drops the zone of stored timestamps; every stored time is UTC.
        return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)

    @classmethod
    def from_model(cls, dispute: OrderDispute) -> "DisputeResponse":
        evidence = dispute.evidence
        return cls(
            id=dispute.id,
            opened_by=OwnerResponse(
                id=dispute.opened_by.id,
                display_name=dispute.opened_by.display_name,
                public_slug=dispute.opened_by.public_slug,
                role=dispute.opened_by.role,
            ),
            explanation=dispute.explanation,
            files=[
                EvidenceFileResponse(
                    id=f.id,
                    filename=f.filename,
                    content_type=f.content_type,
                    size=f.size,
                    url=f"/api/v1/orders/{dispute.order_id}/evidence/{evidence.id}/files/{f.id}",
                    created_at=f.created_at,
                )
                for f in (evidence.files if evidence else [])
            ],
            created_at=dispute.created_at,
            resolved_at=dispute.resolved_at,
            resolution_note=dispute.resolution_note,
        )


class DisputeResolution(BaseModel):
    """ADY-029 implements only ``full_refund``; ADY-032 adds the other outcomes."""

    outcome: Literal["full_refund"]
    note: str


class ResolvedDisputeResponse(BaseModel):
    order_id: uuid.UUID
    status: OrderStatus
    dispute_outcome: str
    refunds: list[RefundResponse]


@router.post(
    "/orders/{order_id}/dispute",
    status_code=status.HTTP_201_CREATED,
    response_model=DisputeResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order cannot be disputed in its state or after the review window",
        },
        status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorResponse, "description": "File size"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "The malware scanner is unavailable",
        },
    },
)
async def open_dispute(
    order_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    explanation: Annotated[str, Form()] = "",
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> DisputeResponse:
    """FR-052: a participant disputes the order with an explanation and optional files."""
    limit = get_settings().max_evidence_bytes
    uploads = [
        (upload.filename or "evidence", await upload.read(limit + 1)) for upload in files or []
    ]
    try:
        order = await service.get_order(session, order_id, account)
        dispute = await disputes.open_dispute(session, order, account, explanation, uploads)
    except OrderError as error:
        raise http_error(error) from None
    return DisputeResponse.from_model(dispute)


@router.get("/orders/{order_id}/dispute", response_model=DisputeResponse, responses=ERRORS)
async def get_dispute(
    order_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> DisputeResponse:
    """The order's dispute, for its two participants."""
    try:
        order = await service.get_order(session, order_id, account)
        dispute = await disputes.find_dispute(session, order)
        if dispute is None:
            raise OrderError(404, "dispute_not_found", "This order has no dispute.")
    except OrderError as error:
        raise http_error(error) from None
    return DisputeResponse.from_model(dispute)


@router.post(
    "/orders/{order_id}/dispute/resolve",
    response_model=ResolvedDisputeResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order is not disputed, or Mono holds no money of it",
        },
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse, "description": "Mono failed"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Payments are not configured",
        },
    },
)
async def resolve_dispute(
    order_id: uuid.UUID,
    data: DisputeResolution,
    moderator: ModerationStaff,
    session: SessionDep,
    mono: MonoDep,
) -> ResolvedDisputeResponse:
    """FR-054 subset (ADY-029): a moderator or administrator resolves a dispute with a full
    refund. Mono refunds every charge by the charged amount and releases any hold; the order
    becomes done only after Mono accepted. Other outcomes are ADY-032."""
    try:
        order = await disputes.staff_order(session, order_id)
        order = await disputes.resolve_with_full_refund(session, order, moderator, data.note, mono)
    except OrderError as error:
        raise http_error(error) from None
    return ResolvedDisputeResponse(
        order_id=order.id,
        status=order.status,
        dispute_outcome=order.dispute_outcome or data.outcome,
        refunds=[RefundResponse.for_viewer(r, order, moderator) for r in order.refunds],
    )
