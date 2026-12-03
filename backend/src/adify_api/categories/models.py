from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from adify_api.core.db import Base


class AdCategory(Base):
    """An internet advertising category (FR-014) that administrators manage (FR-114).

    The slug is permanent: listings, filters, and order snapshots refer to it, so renaming
    changes only ``name``. A deactivated category is not offered for new listings, while
    the listings that use it keep it. A category can be deleted only while no listing uses
    it. ``preset`` is the placement preset (FR-115) that new listings copy.
    """

    __tablename__ = "ad_categories"

    slug: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
    active: Mapped[bool] = mapped_column(default=True)
    # Display order in forms, filters, and on the home page.
    position: Mapped[int] = mapped_column(Integer)
    preset: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
