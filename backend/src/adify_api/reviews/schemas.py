import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

ReviewText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class ReviewCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rating: int
    text: ReviewText = ""


class ReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    author_id: uuid.UUID
    target_id: uuid.UUID
    rating: int
    text: str | None
    created_at: datetime


class PublicReviewResponse(ReviewResponse):
    author_display_name: str
    author_public_slug: str | None
