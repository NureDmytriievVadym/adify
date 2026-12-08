import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from adify_api.accounts.models import Account
from adify_api.core.db import Base
from adify_api.orders.models import OrderEvidence


class OrderDispute(Base):
    """FR-052 (ADY-030): who disputed an order and why. A disputed order can only become done
    (FR-053), so an order has at most one dispute. The attached files are an ordinary evidence
    submission; counter-evidence and the decision arrive with ADY-031 and ADY-032. ADY-029
    records the one decision it needs: a full refund."""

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
