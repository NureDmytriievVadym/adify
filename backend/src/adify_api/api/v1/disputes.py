import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile, status
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.accounts.schemas import ErrorResponse
from adify_api.api.v1.orders import ERRORS, evidence_file_response, http_error
from adify_api.api.v1.sanctions import ModerationStaff
from adify_api.auth.dependencies import CurrentAccount, VerifiedAccount
from adify_api.core.config import get_settings
from adify_api.core.db import get_session
from adify_api.listings.schemas import OwnerResponse
from adify_api.orders import disputes, service, work
from adify_api.orders.dispute_models import OrderDispute
from adify_api.orders.errors import OrderError
from adify_api.orders.fees import provider_share
from adify_api.orders.models import DisputeOutcome, Order, OrderEvidence, OrderStatus
from adify_api.orders.schemas import EvidenceFileResponse, EvidenceResponse
from adify_api.payments.mono import MonoClient, get_mono
from adify_api.payments.schemas import RefundResponse

router = APIRouter(tags=["Disputes"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
MonoDep = Annotated[MonoClient | None, Depends(get_mono)]


def _utc(value: datetime | None) -> datetime | None:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return value if value is None or value.tzinfo else value.replace(tzinfo=UTC)


def _party(account: Account) -> OwnerResponse:
    return OwnerResponse(
        id=account.id,
        display_name=account.display_name,
        public_slug=account.public_slug,
        role=account.role,
    )


# Participants download through the order; moderators through the dispute view (ADY-031).
PARTICIPANT_FILES = "/api/v1/orders/{order}/evidence/{evidence}/files/{file}"
STAFF_FILES = "/api/v1/moderation/disputes/{order}/evidence/{evidence}/files/{file}"


def _files(
    order_id: uuid.UUID, evidence: OrderEvidence | None, urls: str
) -> list[EvidenceFileResponse]:
    return [
        EvidenceFileResponse(
            id=f.id,
            filename=f.filename,
            content_type=f.content_type,
            size=f.size,
            url=urls.format(order=order_id, evidence=evidence.id, file=f.id),
            created_at=_utc(f.created_at),
        )
        for f in (evidence.files if evidence else [])
    ]


def _evidence(evidence: OrderEvidence, urls: str) -> EvidenceResponse:
    return EvidenceResponse(
        id=evidence.id,
        author=_party(evidence.author),
        note=evidence.note,
        files=_files(evidence.order_id, evidence, urls),
        created_at=_utc(evidence.created_at),
    )


class EvidenceRequestResponse(BaseModel):
    """ADY-032: a moderator asked both participants for more evidence until ``due_at``."""

    id: uuid.UUID
    note: str
    created_at: datetime
    due_at: datetime

    @field_validator("created_at", "due_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        return _utc(value)


class DisputeResponse(BaseModel):
    id: uuid.UUID
    opened_by: OwnerResponse
    explanation: str
    files: list[EvidenceFileResponse]
    created_at: datetime
    # FR-090 (ADY-031): the other participant answers until ``evidence_due_at``; a moderator
    # decides only once ``evidence_period_open`` is false.
    evidence_due_at: datetime
    evidence_period_open: bool
    counter_evidence: list[EvidenceResponse]
    # ADY-032: the moderator's requests for more evidence, oldest first. After one, both
    # participants can add evidence until ``evidence_due_at``.
    evidence_requests: list[EvidenceRequestResponse]
    # FR-054: when a moderator decided, how, and why. ``refund_uah`` goes back to the
    # customer's card and the provider keeps ``provider_share_uah`` before the platform fee.
    resolved_at: datetime | None
    resolution_note: str | None
    outcome: DisputeOutcome | None
    refund_uah: Decimal | None
    provider_share_uah: Decimal | None

    @field_validator("created_at", "evidence_due_at", "resolved_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        return _utc(value)

    @classmethod
    def from_model(
        cls, dispute: OrderDispute, order: Order, urls: str = PARTICIPANT_FILES
    ) -> "DisputeResponse":
        decided = order.dispute_outcome is not None
        return cls(
            id=dispute.id,
            opened_by=_party(dispute.opened_by),
            explanation=dispute.explanation,
            files=_files(dispute.order_id, dispute.evidence, urls),
            created_at=dispute.created_at,
            evidence_due_at=dispute.evidence_due_at,
            evidence_period_open=disputes.evidence_period_open(dispute),
            counter_evidence=[_evidence(e, urls) for e in dispute.counter_evidence],
            evidence_requests=[
                EvidenceRequestResponse(
                    id=r.id, note=r.note, created_at=r.created_at, due_at=r.due_at
                )
                for r in dispute.evidence_requests
            ],
            resolved_at=dispute.resolved_at,
            resolution_note=dispute.resolution_note,
            outcome=order.dispute_outcome,
            refund_uah=order.price - provider_share(order) if decided else None,
            provider_share_uah=provider_share(order) if decided else None,
        )


class DisputedOrder(BaseModel):
    """What a moderator needs to know about a disputed order."""

    id: uuid.UUID
    listing_title: str
    status: OrderStatus
    price_uah: Decimal
    # FR-113: the fee taken from what the provider keeps, to preview a decision (ADY-032).
    commission_percent: Decimal
    details: str
    customer: OwnerResponse
    provider: OwnerResponse
    created_at: datetime
    work_started_at: datetime | None

    @field_validator("created_at", "work_started_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        return _utc(value)

    @classmethod
    def from_model(cls, order: Order) -> "DisputedOrder":
        return cls(
            id=order.id,
            listing_title=order.listing.title,
            status=order.status,
            price_uah=order.price,
            commission_percent=order.commission_percent,
            details=order.details,
            customer=_party(order.customer),
            provider=_party(order.provider),
            created_at=order.created_at,
            work_started_at=order.work_started_at,
        )


class DisputeQueueItem(BaseModel):
    order: DisputedOrder
    opened_by: OwnerResponse
    created_at: datetime
    evidence_due_at: datetime
    evidence_period_open: bool
    counter_evidence_count: int

    @field_validator("created_at", "evidence_due_at")
    @classmethod
    def stored_as_utc(cls, value: datetime | None) -> datetime | None:
        return _utc(value)


class DisputeCase(BaseModel):
    """A dispute for the moderator who decides it: the order, the dispute with the
    counter-evidence, and every evidence submission of the order, oldest first."""

    order: DisputedOrder
    dispute: DisputeResponse
    evidence: list[EvidenceResponse]


class DisputeResolution(BaseModel):
    """FR-054: the moderator's decision and the written reason for it. A split names the
    provider's share in whole percent, from 1 to 99; the customer gets the rest back."""

    outcome: DisputeOutcome
    note: str
    provider_percent: int | None = None


class EvidenceRequest(BaseModel):
    """ADY-032: what more the moderator needs; both participants see it."""

    note: str


class ResolvedDisputeResponse(BaseModel):
    order_id: uuid.UUID
    status: OrderStatus
    dispute_outcome: DisputeOutcome
    refund_uah: Decimal
    provider_share_uah: Decimal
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
    return DisputeResponse.from_model(dispute, order)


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
    return DisputeResponse.from_model(dispute, order)


@router.post(
    "/orders/{order_id}/dispute/counter-evidence",
    status_code=status.HTTP_201_CREATED,
    response_model=DisputeResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order is not disputed, or the counter-evidence period ended",
        },
        status.HTTP_413_CONTENT_TOO_LARGE: {"model": ErrorResponse, "description": "File size"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "The malware scanner is unavailable",
        },
    },
)
async def add_counter_evidence(
    order_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    note: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> DisputeResponse:
    """FR-090: the participant who did not open the dispute answers it with a note, files, or
    both until the counter-evidence period ends."""
    limit = get_settings().max_evidence_bytes
    uploads = [
        (upload.filename or "evidence", await upload.read(limit + 1)) for upload in files or []
    ]
    try:
        order = await service.get_order(session, order_id, account)
        dispute = await disputes.add_counter_evidence(session, order, account, note, uploads)
    except OrderError as error:
        raise http_error(error) from None
    return DisputeResponse.from_model(dispute, order)


@router.get("/moderation/disputes", response_model=list[DisputeQueueItem], responses=ERRORS)
async def dispute_queue(_: ModerationStaff, session: SessionDep) -> list[DisputeQueueItem]:
    """The undecided disputes for moderators, those whose counter-evidence period ended first."""
    return [
        DisputeQueueItem(
            order=DisputedOrder.from_model(order),
            opened_by=_party(dispute.opened_by),
            created_at=dispute.created_at,
            evidence_due_at=dispute.evidence_due_at,
            evidence_period_open=disputes.evidence_period_open(dispute),
            counter_evidence_count=len(dispute.counter_evidence),
        )
        for dispute, order in await disputes.open_disputes(session)
    ]


@router.get("/moderation/disputes/{order_id}", response_model=DisputeCase, responses=ERRORS)
async def dispute_case(order_id: uuid.UUID, _: ModerationStaff, session: SessionDep) -> DisputeCase:
    """One dispute with everything a moderator reviews before deciding it (FR-054)."""
    try:
        dispute, order = await disputes.staff_dispute(session, order_id)
    except OrderError as error:
        raise http_error(error) from None
    return DisputeCase(
        order=DisputedOrder.from_model(order),
        dispute=DisputeResponse.from_model(dispute, order, STAFF_FILES),
        evidence=[_evidence(e, STAFF_FILES) for e in order.evidence],
    )


@router.get(
    "/moderation/disputes/{order_id}/evidence/{evidence_id}/files/{file_id}",
    response_class=FileResponse,
    responses=ERRORS,
)
async def dispute_evidence_file(
    order_id: uuid.UUID,
    evidence_id: uuid.UUID,
    file_id: uuid.UUID,
    _: ModerationStaff,
    session: SessionDep,
) -> Response:
    """An evidence file of a disputed order, for the moderator who decides it (FR-054)."""
    try:
        _, order = await disputes.staff_dispute(session, order_id)
        attachment = work.evidence_file(order, evidence_id, file_id)
    except OrderError as error:
        raise http_error(error) from None
    return evidence_file_response(attachment)


@router.post(
    "/orders/{order_id}/dispute/resolve",
    response_model=ResolvedDisputeResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order is not disputed, its counter-evidence period has not "
            "ended, Mono holds too little of it, or an earlier attempt already refunded more "
            "than the decision returns",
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
    """FR-054 (ADY-029, ADY-032): a moderator or administrator decides a dispute with a written
    reason, and the order becomes done.

    - ``full_release``: the provider is paid the price less the platform fee.
    - ``full_refund``: Mono refunds every charge by the charged amount.
    - ``split``: Mono refunds the price less ``provider_percent`` of it; the provider is paid
      for that percent less the platform fee.

    Not before the counter-evidence period ends (FR-090, ADY-031). The order becomes done only
    after Mono accepted the refunds."""
    try:
        order = await disputes.staff_order(session, order_id)
        order = await disputes.resolve_dispute(
            session, order, moderator, data.outcome, data.note, mono, data.provider_percent
        )
    except OrderError as error:
        raise http_error(error) from None
    share = provider_share(order)
    return ResolvedDisputeResponse(
        order_id=order.id,
        status=order.status,
        dispute_outcome=order.dispute_outcome or data.outcome,
        refund_uah=order.price - share,
        provider_share_uah=share,
        refunds=[RefundResponse.for_viewer(r, order, moderator) for r in order.refunds],
    )


@router.post(
    "/orders/{order_id}/dispute/evidence-request",
    response_model=DisputeResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order is not disputed, or its counter-evidence period has not "
            "ended",
        },
    },
)
async def request_evidence(
    order_id: uuid.UUID, data: EvidenceRequest, moderator: ModerationStaff, session: SessionDep
) -> DisputeResponse:
    """FR-054 (ADY-032): the moderator asks both participants for more evidence with a written
    reason. The order stays disputed and a new counter-evidence period starts; both
    participants are notified in the app and by email."""
    try:
        order = await disputes.staff_order(session, order_id)
        dispute = await disputes.request_more_evidence(session, order, moderator, data.note)
    except OrderError as error:
        raise http_error(error) from None
    return DisputeResponse.from_model(dispute, order, STAFF_FILES)
