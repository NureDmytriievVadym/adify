import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from adify_api.accounts.models import Account
from adify_api.categories.presets import PlacementPreset
from adify_api.listings.models import ListingType
from adify_api.listings.schemas import Amount, OwnerResponse, Spec
from adify_api.orders.creatives import (
    can_request_replacement,
    can_upload_creative,
    replacement_blocker,
    replacements_by_creative,
    work_start_blocker,
)
from adify_api.orders.fees import fee_on, platform_fee, provider_payout, provider_share
from adify_api.orders.models import (
    ChangeRequestStatus,
    CreativeContent,
    Order,
    OrderStatus,
    PaymentContext,
    PriceChangeStatus,
    ReplacementStatus,
)
from adify_api.orders.state_machine import PRICE_CHANGEABLE
from adify_api.orders.tracking import can_edit_destination, check_destination_url, tracking_url
from adify_api.payments.schemas import RefundResponse
from adify_api.payouts.iban import mask_iban
from adify_api.payouts.models import Payout, PayoutStatus
from adify_api.platform_settings.service import PlatformSettings

Details = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
ChangeMessage = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class ChangeRequestCreate(BaseModel):
    """FR-042: what the customer wants changed in the submitted work."""

    model_config = ConfigDict(extra="forbid")

    message: ChangeMessage


class ChangeRequestResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    message: str
    status: ChangeRequestStatus
    created_at: datetime
    answered_at: datetime | None


class PayoutResponse(BaseModel):
    """FR-094: the provider's payout for a done order, shown to the provider only."""

    status: PayoutStatus
    amount_uah: Decimal
    platform_fee_uah: Decimal
    commission_percent: Decimal
    iban: str | None
    scheduled_for: date | None
    created_at: datetime

    @classmethod
    def from_payout(cls, payout: Payout) -> "PayoutResponse":
        return cls(
            status=payout.status,
            amount_uah=payout.amount,
            platform_fee_uah=payout.platform_fee,
            commission_percent=payout.commission_percent,
            iban=mask_iban(payout.iban) if payout.iban else None,
            scheduled_for=payout.scheduled_for,
            created_at=payout.created_at,
        )


class PriceChangeCreate(BaseModel):
    """FR-045 (ADY-024): the new agreed price one participant proposes."""

    model_config = ConfigDict(extra="forbid")

    price_uah: Amount


class PriceChangeResponse(BaseModel):
    """ADY-024: a proposal and its answer. An accepted one is a line of the price history:
    the old and new price, who proposed and who accepted it, and when."""

    id: uuid.UUID
    old_price_uah: Decimal
    new_price_uah: Decimal
    status: PriceChangeStatus
    proposed_by: OwnerResponse
    proposed_at: datetime
    answered_by: OwnerResponse | None
    answered_at: datetime | None
    # What the provider would receive at the new price, with the order's commission.
    provider_payout_uah: Decimal
    # Set on acceptance: the difference the customer then had to pay, and what Mono refunded.
    amount_due_uah: Decimal | None
    refunded_uah: Decimal | None


class DestinationLinkUpdate(BaseModel):
    """FR-126: the customer's destination link; ``null`` or an empty string removes it."""

    model_config = ConfigDict(extra="forbid")

    destination_url: str | None

    @field_validator("destination_url")
    @classmethod
    def https_link(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return check_destination_url(value) if value else None


StageTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class StageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: StageTitle
    deadline: date | None = None

    @field_validator("deadline")
    @classmethod
    def deadline_not_past(cls, value: date | None) -> date | None:
        if value is not None and value < datetime.now(UTC).date():
            raise PydanticCustomError(
                "stage_deadline_past", "The stage deadline cannot be in the past."
            )
        return value


class OrderCreate(BaseModel):
    """FR-033, FR-037: the agreement the listing owner records in the chat."""

    model_config = ConfigDict(extra="forbid")

    details: Details
    price_uah: Amount
    deadline: date | None = None
    stages: Annotated[list[StageInput], Field(max_length=10)] = []

    @model_validator(mode="after")
    def deadlines_ahead(self) -> "OrderCreate":
        today = datetime.now(UTC).date()
        if self.deadline is not None and self.deadline < today:
            raise ValueError("The order deadline cannot be in the past.")
        for stage in self.stages:
            if stage.deadline is not None and stage.deadline < today:
                raise ValueError(f"The deadline of “{stage.title}” cannot be in the past.")
            if self.deadline and stage.deadline and stage.deadline > self.deadline:
                raise ValueError(
                    f"The deadline of “{stage.title}” is later than the order deadline."
                )
        return self


class RequirementsSnapshot(BaseModel):
    """FR-118: copied at creation; ``has_requirements`` is false for an ad request without any
    specification lines."""

    listing_type: ListingType
    # The category slug when the order was created.
    category: str
    has_requirements: bool
    specs: list[Spec]
    # FR-115: the listing's placement preset when the order was created; older orders and
    # categories without limits have none.
    preset: PlacementPreset | None = None
    # FR-124: set by creative validation (ADY-055); older snapshots never ask for creatives.
    requires_creatives: bool = False


def _utc(moment: datetime | None) -> datetime | None:
    # SQLite drops the zone of stored timestamps; every stored time is UTC.
    return moment.replace(tzinfo=UTC) if moment and moment.tzinfo is None else moment


def start_deadline(order: Order, timeout_days: int) -> datetime | None:
    """FR-132: when a paid order is canceled unless the provider starts work.

    The timeout counts from the initial hold and continues while an additional payment is
    due before work starts; a price change or additional payment never restarts it. The
    timeout is the current administrator setting (FR-113), as the order job uses it.
    """
    if order.paid_at is None:
        return None
    waiting = order.status == OrderStatus.PAID or (
        order.status == OrderStatus.AWAITING_PAYMENT
        and order.payment_context == PaymentContext.ADDITIONAL
        and order.work_started_at is None
    )
    return _utc(order.paid_at) + timedelta(days=timeout_days) if waiting else None


def amount_due(order: Order) -> Decimal | None:
    """FR-038, FR-045: what the customer pays now, if anything."""
    if order.status != OrderStatus.AWAITING_PAYMENT:
        return None
    if order.payment_context == PaymentContext.ADDITIONAL:
        return order.additional_amount_due
    return order.price


def price_change_blocker(order: Order) -> str | None:
    """ADY-024: why nobody can propose or accept a price change now (FR-045, FR-051)."""
    if order.status == OrderStatus.DISPUTED:
        return "The price cannot change while the order is disputed; a moderator decides it."
    if order.status not in PRICE_CHANGEABLE:
        return "The price of an order that has ended cannot change."
    return None


class CheckResponse(BaseModel):
    """FR-123: one line of a validation report."""

    model_config = ConfigDict(from_attributes=True)

    name: str
    label: str
    passed: bool
    actual: str
    allowed: str


class CreativeResponse(BaseModel):
    id: uuid.UUID
    version: int
    text: str | None
    filename: str | None
    content_type: str | None
    size: int | None
    width: int | None
    height: int | None
    duration_seconds: float | None
    report: list[CheckResponse]
    url: str | None
    created_at: datetime
    # ADY-064: set once a replacement both participants agreed on superseded this version.
    replaced_at: datetime | None = None
    replaced_by_version: int | None = None


class CreativeReplacementResponse(BaseModel):
    """ADY-064: a request to replace ``creative_id`` with the proposed creative. The
    customer agreed by requesting it; ``agreed_at`` is when the provider agreed too."""

    id: uuid.UUID
    creative_id: uuid.UUID
    creative_version: int
    reason: str | None
    text: str | None
    filename: str | None
    content_type: str | None
    size: int | None
    width: int | None
    height: int | None
    duration_seconds: float | None
    report: list[CheckResponse]
    url: str | None
    status: ReplacementStatus
    requested_by: OwnerResponse
    requested_at: datetime
    answered_by: OwnerResponse | None
    answered_at: datetime | None
    agreed_at: datetime | None
    # The version created from the proposal when it took effect.
    new_version: int | None


class StageResponse(BaseModel):
    id: uuid.UUID
    title: str
    deadline: date | None
    completed_at: datetime | None
    completed_by: OwnerResponse | None


class EvidenceFileResponse(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str
    size: int
    url: str
    created_at: datetime


class EvidenceResponse(BaseModel):
    id: uuid.UUID
    author: OwnerResponse
    note: str | None
    files: list[EvidenceFileResponse]
    created_at: datetime


class OrderListing(BaseModel):
    id: uuid.UUID
    title: str
    type: ListingType


class OrderResponse(BaseModel):
    """An order for one of its two participants; contacts are never included (FR-087)."""

    id: uuid.UUID
    status: OrderStatus
    details: str
    price_uah: Decimal
    # FR-045: awaiting the initial amount or the accepted difference; the return state is
    # set only while an additional payment is due.
    payment_context: PaymentContext
    payment_return_status: OrderStatus | None
    additional_amount_due: Decimal | None
    # What the customer pays now: the price before the initial payment, the difference
    # after an accepted increase, otherwise nothing.
    amount_due_uah: Decimal | None
    # ADY-024: price change proposals, oldest first; whether the viewer may propose one now,
    # and why nobody can (a dispute or an ended order).
    price_changes: list[PriceChangeResponse]
    price_change_allowed: bool
    price_change_blocker: str | None
    # FR-113: the commission fixed when the order was created, and what it means in UAH.
    commission_percent: Decimal
    platform_fee_uah: Decimal
    provider_payout_uah: Decimal
    deadline: date | None
    stages: list[StageResponse]
    requirements: RequirementsSnapshot
    # FR-126: the customer's link and the UTM-tagged tracking link built from it. Whether the
    # viewer may change it depends on their role and the order's state.
    destination_url: str | None
    tracking_url: str | None
    destination_editable: bool
    # FR-120: creatives that passed validation, and whether the viewer may add more.
    creatives: list[CreativeResponse]
    creative_upload_allowed: bool
    # ADY-064: replacement requests, oldest first; whether the viewer may request one now,
    # and why nobody can (a dispute).
    creative_replacements: list[CreativeReplacementResponse]
    creative_replacement_allowed: bool
    creative_replacement_blocker: str | None
    listing: OrderListing
    chat_id: uuid.UUID | None
    is_listing_owner: bool
    customer: OwnerResponse
    provider: OwnerResponse
    created_at: datetime
    paid_at: datetime | None
    # FR-132: a paid order not started by then is canceled and its hold released.
    start_deadline: datetime | None
    work_started_at: datetime | None
    # FR-124: why Start work is unavailable while the order is paid, such as a missing creative.
    work_start_blocker: str | None
    canceled_at: datetime | None
    cancel_reason: str | None
    # FR-040–FR-044: the latest submission, acceptance, and every change request, oldest first.
    review_started_at: datetime | None
    completed_at: datetime | None
    # FR-094: the payout of a done order, for its provider; the customer never sees it.
    payout: PayoutResponse | None
    # FR-099 (ADY-033): a monobank chargeback is open; the funds are frozen, the payout blocked.
    funds_frozen: bool
    change_requests: list[ChangeRequestResponse]
    # FR-041: evidence from both participants, oldest first.
    evidence: list[EvidenceResponse]
    # FR-054: a moderator's decision on the dispute (``full_release``, ``full_refund`` or
    # ``split``), and what of the price it returns to the customer (ADY-032).
    dispute_outcome: str | None
    dispute_refund_uah: Decimal | None
    # FR-096–FR-098 (ADY-029): money returned to the customer's card, oldest first.
    refunds: list[RefundResponse]

    @classmethod
    def for_viewer(
        cls, order: Order, viewer: Account, settings: PlatformSettings
    ) -> "OrderResponse":
        def public(account: Account) -> OwnerResponse:
            return OwnerResponse(
                id=account.id,
                display_name=account.display_name,
                public_slug=account.public_slug,
                role=account.role,
            )

        versions = {c.id: c.version for c in order.creatives}
        superseded = replacements_by_creative(order)

        def replaced(creative_id: uuid.UUID) -> dict:
            replacement = superseded.get(creative_id)
            if replacement is None:
                return {"replaced_at": None, "replaced_by_version": None}
            return {
                "replaced_at": replacement.agreed_at,
                "replaced_by_version": versions.get(replacement.new_creative_id),
            }

        def content(item: CreativeContent, url: str) -> dict:
            return {
                "text": item.text,
                "filename": item.filename,
                "content_type": item.content_type,
                "size": item.size,
                "width": item.width,
                "height": item.height,
                "duration_seconds": item.duration_seconds,
                "report": item.report,
                "url": url if item.filename else None,
            }

        return cls(
            id=order.id,
            status=order.status,
            details=order.details,
            price_uah=order.price,
            payment_context=order.payment_context,
            payment_return_status=order.payment_return_status,
            additional_amount_due=order.additional_amount_due,
            amount_due_uah=amount_due(order),
            price_changes=[
                PriceChangeResponse(
                    id=c.id,
                    old_price_uah=c.old_price,
                    new_price_uah=c.new_price,
                    status=c.status,
                    proposed_by=public(c.proposed_by),
                    proposed_at=c.proposed_at,
                    answered_by=public(c.answered_by) if c.answered_by else None,
                    answered_at=c.answered_at,
                    provider_payout_uah=c.new_price - fee_on(c.new_price, order.commission_percent),
                    amount_due_uah=c.amount_due,
                    refunded_uah=c.refunded_amount,
                )
                for c in order.price_changes
            ],
            price_change_allowed=price_change_blocker(order) is None
            and not any(c.status == PriceChangeStatus.PENDING for c in order.price_changes),
            price_change_blocker=price_change_blocker(order),
            commission_percent=order.commission_percent,
            platform_fee_uah=platform_fee(order),
            provider_payout_uah=provider_payout(order),
            deadline=order.deadline,
            stages=[
                StageResponse(
                    id=s.id,
                    title=s.title,
                    deadline=s.deadline,
                    completed_at=s.completed_at,
                    completed_by=public(s.completed_by) if s.completed_by else None,
                )
                for s in order.stages
            ],
            requirements=RequirementsSnapshot.model_validate(order.requirements),
            destination_url=order.destination_url,
            tracking_url=(
                tracking_url(order.destination_url, order.requirements["category"], order.id)
                if order.destination_url
                else None
            ),
            destination_editable=can_edit_destination(order, viewer.id),
            creatives=[
                CreativeResponse(
                    id=c.id,
                    version=c.version,
                    created_at=c.created_at,
                    **replaced(c.id),
                    **content(c, f"/api/v1/orders/{order.id}/creatives/{c.id}/file"),
                )
                for c in order.creatives
            ],
            creative_upload_allowed=can_upload_creative(order, viewer.id),
            creative_replacements=[
                CreativeReplacementResponse(
                    id=r.id,
                    creative_id=r.creative_id,
                    creative_version=versions[r.creative_id],
                    reason=r.reason,
                    status=r.status,
                    requested_by=public(r.requested_by),
                    requested_at=r.requested_at,
                    answered_by=public(r.answered_by) if r.answered_by else None,
                    answered_at=r.answered_at,
                    agreed_at=r.agreed_at,
                    new_version=versions.get(r.new_creative_id) if r.new_creative_id else None,
                    **content(r, f"/api/v1/orders/{order.id}/creative-replacements/{r.id}/file"),
                )
                for r in order.creative_replacements
            ],
            creative_replacement_allowed=can_request_replacement(order, viewer.id),
            creative_replacement_blocker=replacement_blocker(order),
            listing=OrderListing(
                id=order.listing.id, title=order.listing.title, type=order.listing.type
            ),
            chat_id=order.chat_id,
            is_listing_owner=order.owner_id == viewer.id,
            customer=public(order.customer),
            provider=public(order.provider),
            created_at=order.created_at,
            paid_at=order.paid_at,
            start_deadline=start_deadline(order, settings.paid_order_start_timeout_days),
            work_started_at=order.work_started_at,
            work_start_blocker=(
                work_start_blocker(order) if order.status == OrderStatus.PAID else None
            ),
            canceled_at=order.canceled_at,
            cancel_reason=order.cancel_reason,
            review_started_at=order.review_started_at,
            completed_at=order.completed_at,
            payout=(
                PayoutResponse.from_payout(order.payout)
                if order.payout and viewer.id == order.provider_id
                else None
            ),
            funds_frozen=order.funds_frozen,
            change_requests=[
                ChangeRequestResponse.model_validate(r) for r in order.change_requests
            ],
            evidence=[
                EvidenceResponse(
                    id=e.id,
                    author=public(e.author),
                    note=e.note,
                    files=[
                        EvidenceFileResponse(
                            id=f.id,
                            filename=f.filename,
                            content_type=f.content_type,
                            size=f.size,
                            url=f"/api/v1/orders/{order.id}/evidence/{e.id}/files/{f.id}",
                            created_at=f.created_at,
                        )
                        for f in e.files
                    ],
                    created_at=e.created_at,
                )
                for e in order.evidence
            ],
            dispute_outcome=order.dispute_outcome,
            dispute_refund_uah=(
                order.price - provider_share(order) if order.dispute_outcome else None
            ),
            refunds=[RefundResponse.for_viewer(r, order, viewer) for r in order.refunds],
        )


class CreativeUploadResponse(BaseModel):
    """The report of one upload; the creative was stored only if ``accepted``."""

    accepted: bool
    report: list[CheckResponse]
    order: OrderResponse
