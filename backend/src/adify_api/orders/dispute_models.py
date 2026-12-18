import uuid
from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Table, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account
from adify_api.core.db import Base
from adify_api.orders.models import OrderEvidence


class OrderDispute(Base):
    """FR-052 (ADY-030): who disputed an order and why. A disputed order can only become done
    (FR-053), so an order has at most one dispute. The attached files are an ordinary evidence
    submission. ADY-031 adds the other participant's counter-evidence and the period for it
    (FR-090); the decision is ADY-032, and ADY-029 records the one it needs: a full refund."""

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
    # FR-054 (ADY-029 implements the full refund only): who decided, when, and why. The
    # outcome itself is ``Order.dispute_outcome``.
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id"))
    resolution_note: Mapped[str | None] = mapped_column(Text)

    opened_by: Mapped[Account] = relationship(foreign_keys=[opened_by_id], lazy="selectin")
    resolved_by: Mapped[Account | None] = relationship(
        foreign_keys=[resolved_by_id], lazy="selectin"
    )
    evidence: Mapped[OrderEvidence | None] = relationship(lazy="selectin")
    # FR-090: the other participant's answers, each an ordinary evidence submission so it also
    # shows in the order's evidence.
    counter_evidence: Mapped[list[OrderEvidence]] = relationship(
        secondary=lambda: dispute_counter_evidence,
        lazy="selectin",
        order_by=OrderEvidence.created_at,
    )


dispute_counter_evidence = Table(
    "order_dispute_counter_evidence",
    Base.metadata,
    Column("dispute_id", ForeignKey("order_disputes.id", ondelete="CASCADE"), primary_key=True),
    Column("evidence_id", ForeignKey("order_evidence.id", ondelete="CASCADE"), primary_key=True),
)
