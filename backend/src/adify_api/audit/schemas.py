import uuid
from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

from adify_api.accounts.models import AccountRole
from adify_api.audit.models import AuditEntry


class AuditActorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: str
    role: AccountRole


class AuditEntryResponse(BaseModel):
    """FR-070, FR-116: one audited moderator or administrator action."""

    id: uuid.UUID
    actor: AuditActorResponse
    action: str
    target_type: str
    target_id: str
    details: dict[str, Any]
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def utc_if_naive(cls, value: datetime) -> datetime:
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value

    @classmethod
    def from_entry(cls, entry: AuditEntry) -> "AuditEntryResponse":
        return cls(
            id=entry.id,
            actor=AuditActorResponse.model_validate(entry.actor),
            action=entry.action,
            target_type=entry.target_type,
            target_id=entry.target_id,
            details=entry.details,
            created_at=entry.created_at,
        )


class AuditPageResponse(BaseModel):
    items: list[AuditEntryResponse]
    total: int
