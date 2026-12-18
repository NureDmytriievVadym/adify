import uuid
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account, _enum
from adify_api.chargebacks.models import Chargeback, ChargebackStatus
from adify_api.core.db import Base
from adify_api.listings.models import Listing
from adify_api.payments.models import Refund
from adify_api.payouts.models import Payout


class OrderStatus(StrEnum):
    """Order states from SRS §3.4.4; transitions arrive with their order stories."""

    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"
    IN_PROGRESS = "in_progress"
    IN_REVIEW = "in_review"
    DISPUTED = "disputed"
    DONE = "done"
    CANCELED = "canceled"
    REJECTED = "rejected"


class CancelReason(StrEnum):
    """Why an order ended before work started (FR-046, FR-047, FR-048, FR-132)."""

    START_TIMEOUT = "start_timeout"
    # ADY-027: no initial payment within the administrator's unpaid-order timeout.
    UNPAID_TIMEOUT = "unpaid_timeout"
    # ADY-056: the start timeout passed while the order still had no validated creative, so
    # the provider could not start (FR-124); the customer did not supply one in time.
    NO_VALIDATED_CREATIVE = "no_validated_creative"
    # ADY-025: the customer canceled; the order is canceled.
    CUSTOMER_CANCELED = "customer_canceled"
    # ADY-026: the provider rejected; the order is rejected.
    PROVIDER_REJECTED = "provider_rejected"


class PaymentContext(StrEnum):
    """SRS §3.4.4, A.1: awaiting payment for the initial amount or for a price increase."""

    INITIAL = "initial"
    ADDITIONAL = "additional"


class DisputeOutcome(StrEnum):
    """A moderator's final decision on a disputed order (FR-054); each makes the order done.
    Asking for more evidence is not an outcome: the order stays disputed (ADY-032)."""

    # ADY-032: the provider keeps the whole price and is paid as for accepted work.
    FULL_RELEASE = "full_release"
    # ADY-029: the customer gets every charged hryvnia back; the provider is not paid.
    FULL_REFUND = "full_refund"
    # ADY-032: the customer gets part of the price back; the provider is paid for the rest.
    SPLIT = "split"


class ChangeRequestStatus(StrEnum):
    """FR-042–FR-044: a customer's request for changes and the provider's answer."""

    PENDING = "pending"
    AGREED = "agreed"
    DECLINED = "declined"
    # The customer accepted the work before the provider answered.
    WITHDRAWN = "withdrawn"


class ReplacementStatus(StrEnum):
    """ADY-064 (FR-044): the customer's request to replace a creative after work started."""

    PENDING = "pending"
    # Both participants agreed; the proposed creative took effect as a new version.
    AGREED = "agreed"
    # The provider declined; the previous creative stays in effect.
    DECLINED = "declined"
    # The customer accepted the work before the provider answered.
    WITHDRAWN = "withdrawn"


class PriceChangeStatus(StrEnum):
    """FR-045 (ADY-024): one participant proposes a new price; the other accepts or declines."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    # The proposer took it back before an answer.
    WITHDRAWN = "withdrawn"
    # The order ended (done, canceled, or rejected) before anyone answered.
    CLOSED = "closed"


# FR-017: an order is active in any state other than canceled, rejected, or done.
ACTIVE_ORDER_STATUSES = frozenset(OrderStatus) - {
    OrderStatus.DONE,
    OrderStatus.CANCELED,
    OrderStatus.REJECTED,
}


class Order(Base):
    """An order on a listing between its owner and the other chat participant (FR-033, FR-036).

    ``requirements`` is the snapshot of the listing's technical requirements taken at
    creation (FR-118); later listing edits never change it.
    """

    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    listing_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("listings.id"), index=True)
    chat_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chats.id", ondelete="SET NULL"), index=True
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    customer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    provider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    status: Mapped[OrderStatus] = mapped_column(
        _enum(OrderStatus, "order_status"), default=OrderStatus.AWAITING_PAYMENT
    )
    # FR-045, FR-053: whether the current awaiting-payment state is the initial payment or
    # the difference after an accepted price increase.
    payment_context: Mapped[PaymentContext] = mapped_column(
        _enum(PaymentContext, "payment_context"), default=PaymentContext.INITIAL
    )
    # FR-045: the state to return to after the additional payment is confirmed.
    payment_return_status: Mapped[OrderStatus | None] = mapped_column(
        _enum(OrderStatus, "order_payment_return_status")
    )
    # FR-045: the part of an accepted increase still to be paid; null when nothing is due.
    additional_amount_due: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    details: Mapped[str] = mapped_column(Text, default="")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # FR-113: the platform commission when the order was created; later setting changes never
    # change it. Orders from before the setting existed have the then-fixed 10%.
    commission_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=Decimal("10.00"))
    deadline: Mapped[date | None] = mapped_column(Date)
    requirements: Mapped[dict] = mapped_column(JSON)
    # FR-126: where the ad should lead, set by the customer; the tracking link is derived.
    destination_url: Mapped[str | None] = mapped_column(String(2048))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # FR-038: when Mono confirmed the hold; the 7-day start timeout (ADY-021) counts from it.
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-039: the provider confirmed the requirements and Mono charged the held funds.
    work_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    canceled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(String(40))
    # FR-040: when the work was last submitted; the review auto-completion (ADY-027) counts
    # from it, so it is cleared when the provider agrees to make changes.
    review_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-043: when the customer accepted the work.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-054: how a moderator resolved the order's dispute (``DisputeOutcome``); null otherwise.
    dispute_outcome: Mapped[str | None] = mapped_column(String(40))
    # FR-054 (ADY-032): what of the price the decision returns to the customer: the price for
    # a full refund, nothing for a full release, the customer's part of a split. The provider
    # keeps the rest, and the platform fee is taken from that rest (``orders.fees``).
    dispute_refund_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))

    listing: Mapped[Listing] = relationship(lazy="selectin")
    customer: Mapped[Account] = relationship(foreign_keys=[customer_id], lazy="selectin")
    provider: Mapped[Account] = relationship(foreign_keys=[provider_id], lazy="selectin")
    stages: Mapped[list["OrderStage"]] = relationship(
        lazy="selectin", order_by="OrderStage.position", cascade="all, delete-orphan"
    )
    # FR-120: creatives that passed validation, oldest version first.
    creatives: Mapped[list["OrderCreative"]] = relationship(
        lazy="selectin", order_by="OrderCreative.version", cascade="all, delete-orphan"
    )
    evidence: Mapped[list["OrderEvidence"]] = relationship(
        lazy="selectin",
        order_by="OrderEvidence.created_at",
        cascade="all, delete-orphan",
    )
    change_requests: Mapped[list["ChangeRequest"]] = relationship(
        lazy="selectin",
        order_by="ChangeRequest.created_at",
        cascade="all, delete-orphan",
    )
    # FR-057: created when the order is done (ADY-028).
    payout: Mapped[Payout | None] = relationship(lazy="selectin", cascade="all, delete-orphan")
    # ADY-024: price change proposals and their answers, oldest first.
    price_changes: Mapped[list["PriceChange"]] = relationship(
        lazy="selectin",
        order_by="PriceChange.proposed_at",
        cascade="all, delete-orphan",
    )
    # ADY-029: money returned to the customer's card, oldest first.
    refunds: Mapped[list[Refund]] = relationship(
        lazy="selectin", order_by=(Refund.created_at, Refund.id), cascade="all, delete-orphan"
    )
    # ADY-064: requests to replace a creative after work started, oldest first.
    creative_replacements: Mapped[list["CreativeReplacement"]] = relationship(
        lazy="selectin",
        order_by="CreativeReplacement.requested_at",
        cascade="all, delete-orphan",
    )
    # FR-099 (ADY-033): chargebacks monobank reported for the order's charge, oldest first.
    chargebacks: Mapped[list[Chargeback]] = relationship(
        lazy="selectin", order_by="Chargeback.opened_at", cascade="all, delete-orphan"
    )

    @property
    def funds_frozen(self) -> bool:
        """An open chargeback freezes the order's funds and blocks its payout."""
        return any(c.status == ChargebackStatus.OPEN for c in self.chargebacks)


class OrderStage(Base):
    """FR-037: an optional work stage, each with its own optional completion deadline."""

    __tablename__ = "order_stages"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(120))
    deadline: Mapped[date | None] = mapped_column(Date)
    # FR-037: either participant can mark a stage done while work is in progress or review.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    completed_by: Mapped[Account | None] = relationship(lazy="selectin")


class OrderEvidence(Base):
    """FR-041: text, files, or both submitted by an order participant as evidence."""

    __tablename__ = "order_evidence"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    author: Mapped[Account] = relationship(lazy="selectin")
    files: Mapped[list["OrderEvidenceFile"]] = relationship(
        lazy="selectin", order_by="OrderEvidenceFile.created_at", cascade="all, delete-orphan"
    )


class OrderEvidenceFile(Base):
    """An evidence file held in R2 or in the original local storage."""

    __tablename__ = "order_evidence_files"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_evidence.id", ondelete="CASCADE"), index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    checksum: Mapped[str] = mapped_column(String(64))
    r2_key: Mapped[str | None] = mapped_column(String(100))
    # NFR-SEC-004: set after the malware scan; a rejected file never reaches this table.
    scan_result: Mapped[str] = mapped_column(String(20), default="clean")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CreativeContent:
    """A creative's text and file metadata and its validation report (FR-121, FR-123); the
    file bytes live in R2 or in the original local storage."""

    text: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(String(255))
    content_type: Mapped[str | None] = mapped_column(String(100))
    size: Mapped[int | None] = mapped_column(Integer)
    r2_key: Mapped[str | None] = mapped_column(String(100))
    checksum: Mapped[str] = mapped_column(String(64))
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_seconds: Mapped[float | None] = mapped_column(Float)
    # FR-123: every check with its actual and allowed value.
    report: Mapped[list[dict]] = mapped_column(JSON)


class OrderCreative(CreativeContent, Base):
    """FR-120, FR-121 (ADY-055): a creative that passed validation, with its report.

    A creative stays in effect until a replacement both participants agreed on supersedes
    it (ADY-064); the superseded version is kept as history.
    """

    __tablename__ = "order_creatives"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CreativeReplacement(CreativeContent, Base):
    """ADY-064 (FR-044, FR-120, FR-121): the customer proposes a new creative for one in
    effect after work started; it takes effect only when the provider agrees.

    The proposal passed validation against the order's snapshot before it was stored. The
    customer's request is their agreement; ``agreed_at`` is when the provider agreed too.
    """

    __tablename__ = "order_creative_replacements"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    # The creative the customer wants to replace.
    creative_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_creatives.id", ondelete="CASCADE"), index=True
    )
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ReplacementStatus] = mapped_column(
        _enum(ReplacementStatus, "creative_replacement_status"),
        default=ReplacementStatus.PENDING,
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    requested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    answered_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When both participants had agreed, so the replacement took effect.
    agreed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The version created from the proposal on agreement.
    new_creative_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("order_creatives.id", ondelete="SET NULL")
    )

    requested_by: Mapped[Account] = relationship(foreign_keys=[requested_by_id], lazy="selectin")
    # Lets the unit of work insert the new version before it points at it.
    new_creative: Mapped[OrderCreative | None] = relationship(foreign_keys=[new_creative_id])
    answered_by: Mapped[Account | None] = relationship(
        foreign_keys=[answered_by_id], lazy="selectin"
    )


class ChangeRequest(Base):
    """FR-042–FR-044: the customer asks for changes to submitted work; the provider agrees
    (the order goes back in progress) or declines (it stays in review). The parties agree
    how many rounds there are; the system keeps every request as history."""

    __tablename__ = "order_change_requests"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    message: Mapped[str] = mapped_column(Text)
    status: Mapped[ChangeRequestStatus] = mapped_column(
        _enum(ChangeRequestStatus, "change_request_status"), default=ChangeRequestStatus.PENDING
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PriceChange(Base):
    """FR-045 (ADY-024): a proposal to change the agreed price and its answer.

    Either participant proposes; only the other one accepts or declines it, and one proposal
    waits for an answer at a time. An accepted row is the price history: the old and new
    price, who proposed and who accepted, when, and what it meant for the money. A refund is
    what Mono returned after work started; the amount due is the difference the customer had
    to pay after the change.
    """

    __tablename__ = "order_price_changes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), index=True
    )
    old_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    new_price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    status: Mapped[PriceChangeStatus] = mapped_column(
        _enum(PriceChangeStatus, "price_change_status"), default=PriceChangeStatus.PENDING
    )
    proposed_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    proposed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    answered_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set on acceptance: the difference the customer then had to pay, and what Mono refunded.
    amount_due: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    refunded_amount: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))

    proposed_by: Mapped[Account] = relationship(foreign_keys=[proposed_by_id], lazy="selectin")
    answered_by: Mapped[Account | None] = relationship(
        foreign_keys=[answered_by_id], lazy="selectin"
    )
