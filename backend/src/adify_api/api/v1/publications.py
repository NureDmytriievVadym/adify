import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from adify_api.api.v1.orders import ERRORS, http_error
from adify_api.auth.dependencies import CurrentAccount
from adify_api.core.db import get_session
from adify_api.orders import publication, service
from adify_api.orders.errors import OrderError
from adify_api.orders.publication_models import OrderPublication

router = APIRouter(tags=["Publication"])

SessionDep = Annotated[AsyncSession, Depends(get_session)]


class WarningResponse(BaseModel):
    code: str
    message: str


class PublicationResponse(BaseModel):
    """FR-127: the URL where the provider says the ad was published and what the check found.
    ``warnings`` is empty when the page answered and its domain is a verified website of the
    provider. Warnings never stop the customer from accepting the work."""

    url: str
    submitted_at: datetime
    checked_at: datetime
    reachable: bool | None
    status_code: int | None
    domain_result: Literal["matched", "mismatch", "no_verified_websites"]
    matched_domain: str | None
    warnings: list[WarningResponse]

    @field_validator("submitted_at", "checked_at")
    @classmethod
    def stored_as_utc(cls, value: datetime) -> datetime:
        # SQLite drops the zone of stored timestamps; every stored time is UTC.
        return value if value.tzinfo else value.replace(tzinfo=UTC)

    @classmethod
    def from_model(cls, record: OrderPublication) -> "PublicationResponse":
        return cls(
            url=record.url,
            submitted_at=record.submitted_at,
            checked_at=record.checked_at,
            reachable=record.reachable,
            status_code=record.status_code,
            domain_result=record.domain_result,  # type: ignore[arg-type]
            matched_domain=record.matched_domain,
            warnings=[WarningResponse(**item) for item in publication.warnings(record)],
        )


@router.get("/orders/{order_id}/publication", response_model=PublicationResponse, responses=ERRORS)
async def get_publication(
    order_id: uuid.UUID, account: CurrentAccount, session: SessionDep
) -> PublicationResponse:
    """FR-127: the publication URL and its check, for the order's two participants."""
    try:
        order = await service.get_order(session, order_id, account)
        record = await publication.find_publication(session, order)
        if record is None:
            raise OrderError(404, "publication_not_found", "No publication URL was submitted.")
    except OrderError as error:
        raise http_error(error) from None
    return PublicationResponse.from_model(record)
