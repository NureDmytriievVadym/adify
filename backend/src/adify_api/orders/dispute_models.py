import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account
from adify_api.core.db import Base
from adify_api.orders.models import OrderEvidence


class DisputeEvidenceRequest(Base):
    """FR-054 (ADY-032): a moderator asked both participants for more evidence. The dispute
    stays open and a new counter-evidence period ends at ``due_at``."""

    __tablename__ = "order_dispute_evidence_requests"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    dispute_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_disputes.id", ondelete="CASCADE"), index=True
    )
    requested_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"))
    # What the moderator needs; both participants see it.
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OrderDispute(Base):
    """FR-052 (ADY-030): who disputed an order and why. A disputed order can only become done
    (FR-053), so an order has at most one dispute. The attached files are an ordinary evidence
    submission. ADY-031 adds the other participant's counter-evidence and the period for it
    (FR-090). ADY-032 records the moderator's decision, or the requests for more evidence that
    keep the dispute open."""

    __tablename__ = "order_disputes"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), unique=True
    )
    opened_by_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id"), index=True)
    explanation: Mapped[str] = mapped_column(Text)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("order_evidence.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # FR-090 (ADY-031): the other participant adds counter-evidence until this moment, and a
    # moderator decides only after it.
    evidence_due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # ADY-060 (T3): the ``evidence_due_at`` the 24-hour reminder push was sent for. A new
    # deadline differs from it, so a request for more evidence re-arms the reminder.
    evidence_reminder_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FR-054: who decided, when, and why. The outcome and the amounts are on the order
    # (``Order.dispute_outcome``, ``Order.dispute_refund_amount``).
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    resolution_note: Mapped[str | None] = mapped_column(Text)

    opened_by: Mapped[Account] = relationship(foreign_keys=[opened_by_id], lazy="selectin")
    resolved_by: Mapped[Account | None] = relationship(
        foreign_keys=[resolved_by_id], lazy="selectin"
    )
    evidence: Mapped[OrderEvidence | None] = relationship(lazy="selectin")
    # FR-090: the other participant's answers, each an ordinary evidence submission so it also
    # shows in the order's evidence. After a moderator asks for more evidence (ADY-032), the
    # participant who opened the dispute can add to it too.
    counter_evidence: Mapped[list[OrderEvidence]] = relationship(
        secondary=lambda: dispute_counter_evidence,
        lazy="selectin",
        order_by=OrderEvidence.created_at,
    )
    # ADY-032: the moderator's requests for more evidence, oldest first.
    evidence_requests: Mapped[list[DisputeEvidenceRequest]] = relationship(
        lazy="selectin",
        order_by=DisputeEvidenceRequest.created_at,
        cascade="all, delete-orphan",
    )


dispute_counter_evidence = Table(
    "order_dispute_counter_evidence",
    Base.metadata,
    Column("dispute_id", ForeignKey("order_disputes.id", ondelete="CASCADE"), primary_key=True),
    Column("evidence_id", ForeignKey("order_evidence.id", ondelete="CASCADE"), primary_key=True),
)
