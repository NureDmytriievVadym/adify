import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class OrderPublication(Base):
    """FR-127 (ADY-059): the URL where the provider says the ad was published, and what the
    check of that URL found. One per order: submitting again after changes replaces it.

    The check never decides anything: a failed or mismatched result is only a warning for the
    customer (FR-127), so every column is a plain record of what was seen.
    """

    __tablename__ = "order_publications"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("orders.id", ondelete="CASCADE"), unique=True
    )
    url: Mapped[str] = mapped_column(String(2048))
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Whether the URL answered with a success status; ``None`` when the check itself failed.
    reachable: Mapped[bool | None] = mapped_column(Boolean)
    status_code: Mapped[int | None] = mapped_column(Integer)
    # Why it was not reachable: dns, blocked, timeout, unreachable, bad_status,
    # too_many_redirects, or check_failed. ``None`` when it was reachable.
    failure: Mapped[str | None] = mapped_column(String(30))
    # matched, mismatch, or no_verified_websites (FR-127, Section 3.2.7).
    domain_result: Mapped[str] = mapped_column(String(30))
    matched_domain: Mapped[str | None] = mapped_column(String(253))
