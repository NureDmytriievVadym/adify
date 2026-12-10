import uuid
from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.models import Account
from adify_api.accounts.schemas import ErrorResponse
from adify_api.api.v1.chats import http_error as chat_http_error
from adify_api.auth.dependencies import CurrentAccount, VerifiedAccount, require_participant_account
from adify_api.chats import service as chats
from adify_api.chats.service import ChatError
from adify_api.core import storage
from adify_api.core.config import get_settings
from adify_api.core.db import get_session
from adify_api.orders import (
    creative_replacement,
    creative_upload,
    review,
    service,
    work,
    workflow,
)
from adify_api.orders.models import Order, OrderEvidenceFile
from adify_api.orders.schemas import (
    ChangeRequestCreate,
    CheckResponse,
    CreativeUploadResponse,
    DestinationLinkUpdate,
    OrderCreate,
    OrderResponse,
    StageInput,
)
from adify_api.orders.service import OrderError
from adify_api.payments import service as payments
from adify_api.payments.mono import MonoClient, get_mono
from adify_api.platform_settings.service import current_settings

router = APIRouter(tags=["Orders"], dependencies=[Depends(require_participant_account)])

SessionDep = Annotated[AsyncSession, Depends(get_session)]
MonoDep = Annotated[MonoClient | None, Depends(get_mono)]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not allowed"},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "Not found"},
}


def http_error(error: OrderError) -> HTTPException:
    detail = [{"loc": ["body"], "msg": error.msg, "type": error.type}]
    return HTTPException(status_code=error.status_code, detail=detail)


async def _view(session: AsyncSession, order: Order, account: Account) -> OrderResponse:
    """The order for one participant, with the timeouts in effect now (FR-113)."""
    return OrderResponse.for_viewer(order, account, await current_settings(session))


@router.post(
    "/chats/{chat_id}/orders",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The listing is paused, expired, or deleted",
        }
    },
)
async def create_order(
    chat_id: uuid.UUID, data: OrderCreate, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-031, FR-033: the listing owner creates an order awaiting payment (FR-035)."""
    try:
        chat = await chats.get_chat(session, chat_id, account)
        order = await service.create_order(session, chat, account, data)
    except ChatError as error:
        raise chat_http_error(error) from None
    except OrderError as error:
        raise http_error(error) from None
    return await _view(session, order, account)


@router.get("/chats/{chat_id}/orders", response_model=list[OrderResponse], responses=ERRORS)
async def chat_orders(
    chat_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> list[OrderResponse]:
    """Orders created in this chat, newest first, for its two participants."""
    try:
        chat = await chats.get_chat(session, chat_id, account)
    except ChatError as error:
        raise chat_http_error(error) from None
    settings = await current_settings(session)
    orders = await service.chat_orders(session, chat)
    return [OrderResponse.for_viewer(o, account, settings) for o in orders]


@router.get("/orders", response_model=list[OrderResponse], responses=ERRORS)
async def my_orders(account: CurrentAccount, session: SessionDep) -> list[OrderResponse]:
    """The signed-in user's orders as customer or provider, newest first."""
    settings = await current_settings(session)
    orders = await service.my_orders(session, account)
    return [OrderResponse.for_viewer(o, account, settings) for o in orders]


@router.get("/orders/{order_id}", response_model=OrderResponse, responses=ERRORS)
async def get_order(
    order_id: uuid.UUID, account: CurrentAccount, session: SessionDep, mono: MonoDep
) -> OrderResponse:
    """One order for its customer and provider only.

    Pending refunds are refreshed from Mono first (ADY-029).
    """
    try:
        order = await service.get_order(session, order_id, account)
    except OrderError as error:
        raise http_error(error) from None
    await payments.sync_refunds(session, order, mono)
    return await _view(session, order, account)


@router.put(
    "/orders/{order_id}/destination-link",
    response_model=OrderResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "The order is disputed or has ended",
        }
    },
)
async def set_destination_link(
    order_id: uuid.UUID, data: DestinationLinkUpdate, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-126: the customer sets an https destination link; the tracking link is derived."""
    return await _act(
        session,
        order_id,
        account,
        lambda order: service.set_destination_link(session, order, account, data.destination_url),
    )


@router.post(
    "/orders/{order_id}/start",
    response_model=OrderResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Not paid, or a validated creative is missing",
        },
        status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse, "description": "Mono failed"},
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "Payments are not configured",
        },
    },
)
async def start_work(
    order_id: uuid.UUID, account: VerifiedAccount, session: SessionDep, mono: MonoDep
) -> OrderResponse:
    """FR-039: the provider starts a paid order; Mono charges the held funds (FR-056).

    Blocked while the order needs a validated creative it does not have (FR-124).
    """
    try:
        order = await service.get_order(session, order_id, account)
        order = await workflow.start_work(session, order, account, mono)
    except OrderError as error:
        raise http_error(error) from None
    return await _view(session, order, account)


REVIEW_ERRORS = ERRORS | {
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The order is not in the required state",
    }
}


async def _act(
    session: AsyncSession,
    order_id: uuid.UUID,
    account: Account,
    action: Callable[[Order], Awaitable[Order]],
) -> OrderResponse:
    """Loads the order for a participant, applies one review action, and answers with it."""
    try:
        order = await service.get_order(session, order_id, account)
        order = await action(order)
    except OrderError as error:
        raise http_error(error) from None
    return await _view(session, order, account)


@router.post("/orders/{order_id}/review", response_model=OrderResponse, responses=REVIEW_ERRORS)
async def submit_for_review(
    order_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-040: the provider submits work in progress; the order goes to review."""
    return await _act(
        session, order_id, account, lambda o: review.submit_for_review(session, o, account)
    )


@router.post("/orders/{order_id}/accept", response_model=OrderResponse, responses=REVIEW_ERRORS)
async def accept_work(
    order_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-043: the customer accepts the submitted work; the order is done."""
    return await _act(session, order_id, account, lambda o: review.accept_work(session, o, account))


@router.post(
    "/orders/{order_id}/change-requests",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    responses=REVIEW_ERRORS,
)
async def request_changes(
    order_id: uuid.UUID, data: ChangeRequestCreate, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-042: the customer asks for changes; one request waits for an answer at a time."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: review.request_changes(session, o, account, data.message),
    )


@router.post(
    "/orders/{order_id}/change-requests/{request_id}/agree",
    response_model=OrderResponse,
    responses=REVIEW_ERRORS,
)
async def agree_to_changes(
    order_id: uuid.UUID, request_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-044: the provider agrees to make the changes; the order is back in progress."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: review.answer_change_request(session, o, account, request_id, agree=True),
    )


@router.post(
    "/orders/{order_id}/change-requests/{request_id}/decline",
    response_model=OrderResponse,
    responses=REVIEW_ERRORS,
)
async def decline_changes(
    order_id: uuid.UUID, request_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-044: the provider declines the changes; the order stays in review."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: review.answer_change_request(session, o, account, request_id, agree=False),
    )


END_ERRORS = REVIEW_ERRORS | {
    status.HTTP_502_BAD_GATEWAY: {"model": ErrorResponse, "description": "Mono failed"},
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "Payments are not configured",
    },
}


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse, responses=END_ERRORS)
async def cancel_order(
    order_id: uuid.UUID, account: VerifiedAccount, session: SessionDep, mono: MonoDep
) -> OrderResponse:
    """FR-046: the customer cancels before work starts; Mono releases any held funds.

    After Start work the order can only be disputed.
    """
    return await _act(
        session, order_id, account, lambda o: workflow.cancel_order(session, o, account, mono)
    )


@router.post("/orders/{order_id}/reject", response_model=OrderResponse, responses=END_ERRORS)
async def reject_order(
    order_id: uuid.UUID, account: VerifiedAccount, session: SessionDep, mono: MonoDep
) -> OrderResponse:
    """FR-047: the provider rejects before work starts; Mono releases any held funds."""
    return await _act(
        session, order_id, account, lambda o: workflow.reject_order(session, o, account, mono)
    )


WORK_ERRORS = REVIEW_ERRORS | {
    status.HTTP_413_CONTENT_TOO_LARGE: {
        "model": ErrorResponse,
        "description": "An evidence file is larger than the limit",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "The malware scanner is unavailable",
    },
}


@router.post(
    "/orders/{order_id}/stages",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    responses=WORK_ERRORS,
)
async def add_stage(
    order_id: uuid.UUID, data: StageInput, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """FR-037: either participant adds a work stage while the order is being worked."""
    return await _act(
        session, order_id, account, lambda order: work.add_stage(session, order, account, data)
    )


@router.post(
    "/orders/{order_id}/stages/{stage_id}/complete",
    response_model=OrderResponse,
    responses=WORK_ERRORS,
)
async def complete_stage(
    order_id: uuid.UUID,
    stage_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
) -> OrderResponse:
    """FR-037: either participant marks a work stage as done."""
    return await _act(
        session,
        order_id,
        account,
        lambda order: work.complete_stage(session, order, account, stage_id),
    )


@router.post(
    "/orders/{order_id}/stages/{stage_id}/reopen",
    response_model=OrderResponse,
    responses=WORK_ERRORS,
)
async def reopen_stage(
    order_id: uuid.UUID,
    stage_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
) -> OrderResponse:
    """FR-037: either participant reopens a completed work stage."""
    return await _act(
        session,
        order_id,
        account,
        lambda order: work.reopen_stage(session, order, account, stage_id),
    )


@router.post(
    "/orders/{order_id}/evidence",
    status_code=status.HTTP_201_CREATED,
    response_model=OrderResponse,
    responses=WORK_ERRORS,
)
async def add_evidence(
    order_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    note: Annotated[str | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> OrderResponse:
    """FR-041: submit a note, files, or both as evidence; every file is malware-scanned."""
    settings = get_settings()
    uploads = [
        (
            upload.filename or "evidence",
            await upload.read(settings.max_evidence_bytes + 1),
        )
        for upload in files or []
    ]
    return await _act(
        session,
        order_id,
        account,
        lambda order: work.add_evidence(session, order, account, note, uploads),
    )


@router.get(
    "/orders/{order_id}/evidence/{evidence_id}/files/{file_id}",
    response_class=FileResponse,
    responses=ERRORS,
)
async def download_evidence_file(
    order_id: uuid.UUID,
    evidence_id: uuid.UUID,
    file_id: uuid.UUID,
    account: CurrentAccount,
    session: SessionDep,
) -> FileResponse:
    """An evidence file for the two order participants only."""
    try:
        order = await service.get_order(session, order_id, account)
        attachment = work.evidence_file(order, evidence_id, file_id)
    except OrderError as error:
        raise http_error(error) from None
    return evidence_file_response(attachment)


def evidence_file_response(attachment: OrderEvidenceFile) -> FileResponse:
    """The stored file; images and PDFs open in the browser, everything else downloads.
    Shared with the moderators' dispute view (ADY-031)."""
    path = storage.path_of(attachment.id)
    if not path.is_file():
        raise http_error(
            OrderError(404, "evidence_file_missing", "This file is no longer available.")
        )
    inline = attachment.content_type in {
        "image/jpeg",
        "image/png",
        "image/gif",
        "image/webp",
        "application/pdf",
    }
    return FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.filename,
        content_disposition_type="inline" if inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post(
    "/orders/{order_id}/creatives",
    response_model=CreativeUploadResponse,
    responses=ERRORS
    | {
        status.HTTP_409_CONFLICT: {
            "model": ErrorResponse,
            "description": "Work has started, or the order has too many creatives",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "The malware scanner is unavailable",
        },
    },
)
async def upload_creative(
    order_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
) -> CreativeUploadResponse:
    """FR-120, FR-121, FR-123: the customer uploads a file, a text, or both. The answer is
    the validation report; the creative is stored only if every check passed."""
    try:
        order = await service.get_order(session, order_id, account)
        upload = None
        if file is not None:
            limit = creative_upload.size_limit(order)
            upload = (file.filename or "creative", await file.read(limit + 1))
        inspection = await creative_upload.upload_creative(session, order, account, upload, text)
    except OrderError as error:
        raise http_error(error) from None
    return CreativeUploadResponse(
        accepted=inspection.passed,
        report=[CheckResponse.model_validate(check) for check in inspection.checks],
        order=OrderResponse.for_viewer(order, account, await current_settings(session)),
    )


@router.get(
    "/orders/{order_id}/creatives/{creative_id}/file",
    response_class=FileResponse,
    responses=ERRORS,
)
async def download_creative_file(
    order_id: uuid.UUID, creative_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> FileResponse:
    """A creative file for the two order participants only."""
    try:
        order = await service.get_order(session, order_id, account)
        creative = creative_upload.creative_file(order, creative_id)
    except OrderError as error:
        raise http_error(error) from None
    path = storage.path_of(creative.id)
    if not path.is_file():
        raise http_error(
            OrderError(404, "creative_file_missing", "This file is no longer available.")
        )
    return FileResponse(
        path,
        media_type=creative.content_type,
        filename=creative.filename,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )


REPLACEMENT_ERRORS = ERRORS | {
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The order is disputed or not in progress or review, a request waits for "
        "an answer, or the creative was already replaced",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "The malware scanner is unavailable",
    },
}


@router.post(
    "/orders/{order_id}/creative-replacements",
    response_model=CreativeUploadResponse,
    responses=REPLACEMENT_ERRORS,
)
async def request_creative_replacement(
    order_id: uuid.UUID,
    account: VerifiedAccount,
    session: SessionDep,
    creative_id: Annotated[uuid.UUID, Form()],
    file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
    reason: Annotated[str | None, Form()] = None,
) -> CreativeUploadResponse:
    """ADY-064 (FR-044, FR-121): the customer proposes a new creative for ``creative_id``.

    The proposal is checked against the order's snapshot; only a passing one is kept, as a
    request the provider must agree to before anything is replaced."""
    try:
        order = await service.get_order(session, order_id, account)
        upload = None
        if file is not None:
            limit = creative_upload.size_limit(order)
            upload = (file.filename or "creative", await file.read(limit + 1))
        inspection = await creative_replacement.request_replacement(
            session, order, account, creative_id, upload, text, reason
        )
    except OrderError as error:
        raise http_error(error) from None
    return CreativeUploadResponse(
        accepted=inspection.passed,
        report=[CheckResponse.model_validate(check) for check in inspection.checks],
        order=await _view(session, order, account),
    )


@router.post(
    "/orders/{order_id}/creative-replacements/{replacement_id}/agree",
    response_model=OrderResponse,
    responses=REPLACEMENT_ERRORS,
)
async def agree_to_creative_replacement(
    order_id: uuid.UUID, replacement_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """ADY-064: the provider agrees; the proposal takes effect as a new creative version."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: creative_replacement.answer_replacement(
            session, o, account, replacement_id, agree=True
        ),
    )


@router.post(
    "/orders/{order_id}/creative-replacements/{replacement_id}/decline",
    response_model=OrderResponse,
    responses=REPLACEMENT_ERRORS,
)
async def decline_creative_replacement(
    order_id: uuid.UUID, replacement_id: uuid.UUID, account: VerifiedAccount, session: SessionDep
) -> OrderResponse:
    """ADY-064: the provider declines; the previous creative stays in effect."""
    return await _act(
        session,
        order_id,
        account,
        lambda o: creative_replacement.answer_replacement(
            session, o, account, replacement_id, agree=False
        ),
    )


@router.get(
    "/orders/{order_id}/creative-replacements/{replacement_id}/file",
    response_class=FileResponse,
    responses=ERRORS,
)
async def download_creative_replacement_file(
    order_id: uuid.UUID, replacement_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> FileResponse:
    """The proposed file of a replacement request, for the two order participants only."""
    try:
        order = await service.get_order(session, order_id, account)
        replacement = creative_replacement.replacement_file(order, replacement_id)
    except OrderError as error:
        raise http_error(error) from None
    path = storage.path_of(replacement.id)
    if not path.is_file():
        raise http_error(
            OrderError(404, "creative_file_missing", "This file is no longer available.")
        )
    return FileResponse(
        path,
        media_type=replacement.content_type,
        filename=replacement.filename,
        content_disposition_type="attachment",
        headers={"X-Content-Type-Options": "nosniff"},
    )
