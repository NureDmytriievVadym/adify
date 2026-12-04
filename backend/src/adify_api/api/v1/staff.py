import logging
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Path,
    Query,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.accounts.schemas import ErrorResponse
from adify_api.auth.dependencies import AdministratorAccount
from adify_api.auth.service import deliver_password_reset
from adify_api.core.db import get_session
from adify_api.core.mail import DeliveryError
from adify_api.staff import service
from adify_api.staff.schemas import StaffAccountResponse, StaffChangeResponse, StaffCreate
from adify_api.staff.service import StaffError

router = APIRouter(tags=["Staff accounts"])
logger = logging.getLogger(__name__)

SessionDep = Annotated[AsyncSession, Depends(get_session)]
StaffId = Annotated[uuid.UUID, Path()]

ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse, "description": "Not signed in"},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse, "description": "Not an administrator"},
}
STAFF_ERRORS = ERRORS | {
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse, "description": "No such staff account"},
    status.HTTP_409_CONFLICT: {
        "model": ErrorResponse,
        "description": "The email or phone is taken, the account is already (in)active, "
        "or it is the last active administrator",
    },
}


def _http_error(error: StaffError) -> HTTPException:
    loc = ["body", error.field] if error.field else ["body"]
    return HTTPException(
        status_code=error.status_code,
        detail=[{"loc": loc, "msg": error.msg, "type": error.type}],
    )


async def _deliver_reset(account, token: str) -> None:
    # A mail outage must not undo the account action; the administrator can send another link.
    try:
        await deliver_password_reset(account, token)
    except DeliveryError:
        logger.exception("Could not email the password reset link to staff account %s", account.id)


@router.get("/admin/staff", response_model=list[StaffAccountResponse], responses=ERRORS)
async def list_staff(
    account: AdministratorAccount, session: SessionDep
) -> list[StaffAccountResponse]:
    """FR-109–FR-112: every moderator and administrator with its state.

    ``last_active_administrator`` marks the one account FR-112 protects from deactivation.
    """
    return [
        StaffAccountResponse.from_account(
            row.account, last_active_administrator=row.last_active_administrator
        )
        for row in await service.list_staff(session)
    ]


@router.post(
    "/admin/staff",
    status_code=status.HTTP_201_CREATED,
    response_model=StaffAccountResponse,
    responses=STAFF_ERRORS,
)
async def create_staff(
    data: StaffCreate, account: AdministratorAccount, session: SessionDep
) -> StaffAccountResponse:
    """FR-109, FR-111: create a moderator or administrator; public registration cannot.

    The account is active at once and its email and phone count as verified, because an
    administrator vouches for them. Share the initial password securely; the reset endpoint
    can email a single-use link instead.
    """
    try:
        created = await service.create_staff(session, account, data)
    except StaffError as error:
        raise _http_error(error) from None
    return StaffAccountResponse.from_account(created)


@router.post(
    "/admin/staff/{staff_id}/deactivate",
    response_model=StaffAccountResponse,
    responses=STAFF_ERRORS,
)
async def deactivate_staff(
    staff_id: StaffId, account: AdministratorAccount, session: SessionDep
) -> StaffAccountResponse:
    """FR-111, FR-112: block sign-in for a staff account, except the last active administrator.

    An already signed-in staff member is blocked on the next request because every request
    checks the account status; refresh tokens are revoked as well.
    """
    try:
        changed = await service.deactivate_staff(session, account, staff_id)
    except StaffError as error:
        raise _http_error(error) from None
    return StaffAccountResponse.from_account(changed)


@router.post(
    "/admin/staff/{staff_id}/reactivate",
    response_model=StaffAccountResponse,
    responses=STAFF_ERRORS,
)
async def reactivate_staff(
    staff_id: StaffId, account: AdministratorAccount, session: SessionDep
) -> StaffAccountResponse:
    """FR-111: let a staff account that an administrator deactivated sign in again."""
    try:
        changed = await service.reactivate_staff(session, account, staff_id)
    except StaffError as error:
        raise _http_error(error) from None
    return StaffAccountResponse.from_account(changed)


@router.post(
    "/admin/staff/{staff_id}/password-reset",
    status_code=status.HTTP_202_ACCEPTED,
    responses=STAFF_ERRORS,
)
async def reset_staff_password(
    staff_id: StaffId,
    account: AdministratorAccount,
    session: SessionDep,
    background: BackgroundTasks,
) -> Response:
    """FR-111: email an active staff member a single-use password reset link."""
    try:
        target, token = await service.request_password_reset(session, account, staff_id)
    except StaffError as error:
        raise _http_error(error) from None
    background.add_task(_deliver_reset, target, token)
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.get("/admin/staff/history", response_model=list[StaffChangeResponse], responses=ERRORS)
async def staff_history(
    account: AdministratorAccount,
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[StaffChangeResponse]:
    """FR-116: the latest staff-account changes, newest first."""
    entries = await service.staff_changes(session, limit)
    return [StaffChangeResponse.from_entry(entry) for entry in entries]
