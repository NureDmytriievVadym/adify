import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from adify_api.moderation.models import ReportReason, ReportTarget


class ReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_type: ReportTarget
    target_id: uuid.UUID
    reason: ReportReason
    description: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$"
        ),
    ]


class ReportReceipt(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: str


class ReportResponse(ReportReceipt):
    author_id: uuid.UUID
    target_type: ReportTarget
    target_id: uuid.UUID
    target_text: str | None
    reason: ReportReason
    description: str
    created_at: datetime
