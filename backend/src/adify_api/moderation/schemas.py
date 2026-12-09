import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator, model_validator

from adify_api.accounts.models import AccountRole
from adify_api.chats.messages import MessageResponse
from adify_api.moderation.models import ReportReason, ReportStatus, ReportTarget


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

    @field_validator("created_at")
    @classmethod
    def utc_if_naive(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class ReportPerson(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    public_slug: str | None
    role: AccountRole


class ReportEntry(ReportResponse):
    reporter: ReportPerson
    reported_user: ReportPerson | None
    reported_user_id: uuid.UUID | None
    target_title: str | None
    review_profile_id: uuid.UUID | None
    review_rating: int | None
    target_removed: bool
    dismissal_reason: str | None
    resolution_details: str | None


DecisionText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=2000, pattern=r"^[^\x00]*$"),
]


class ReportStatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal[ReportStatus.IN_REVIEW, ReportStatus.RESOLVED, ReportStatus.DISMISSED]
    reason: DecisionText | None = None
    resolution_details: DecisionText | None = None

    @model_validator(mode="after")
    def validate_decision_text(self) -> Self:
        if self.status == ReportStatus.DISMISSED and self.reason is None:
            raise ValueError("A dismissal reason is required.")
        if self.status != ReportStatus.DISMISSED and self.reason is not None:
            raise ValueError("A reason can only be provided when dismissing a report.")
        if self.status == ReportStatus.RESOLVED and self.resolution_details is None:
            raise ValueError("Resolution details are required.")
        if self.status != ReportStatus.RESOLVED and self.resolution_details is not None:
            raise ValueError("Resolution details can only be provided when resolving a report.")
        return self


class ReportPage(BaseModel):
    items: list[ReportEntry]
    total: int
    statuses: list[ReportStatus]


class ReportedChat(BaseModel):
    reported_message_id: uuid.UUID
    participants: list[ReportPerson]
    messages: list[MessageResponse]
