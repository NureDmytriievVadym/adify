import uuid
from datetime import datetime
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, field_validator
from pydantic_core import PydanticCustomError

from adify_api.audit.models import AuditEntry
from adify_api.platform_settings.models import StoredSetting
from adify_api.platform_settings.service import SPEC_BY_KEY, PlatformSettings, SettingSpec


class SettingResponse(BaseModel):
    """One setting with what the settings page needs to edit and explain it."""

    key: str
    group: str
    label: str
    description: str
    unit: str
    value: Decimal
    default: Decimal
    minimum: Decimal
    maximum: Decimal
    decimal_places: int
    limit_note: str
    # When an administrator last changed it; ``null`` while it still has its default.
    updated_at: datetime | None

    @classmethod
    def build(cls, spec: SettingSpec, value: Decimal | int, stored: StoredSetting | None) -> Self:
        return cls(
            key=spec.key,
            group=spec.group,
            label=spec.label,
            description=spec.description,
            unit=spec.unit,
            value=Decimal(value),
            default=spec.typed(spec.default),
            minimum=spec.minimum,
            maximum=spec.maximum,
            decimal_places=spec.decimal_places,
            limit_note=spec.limit_note,
            updated_at=stored.updated_at if stored else None,
        )


class PlatformSettingsResponse(BaseModel):
    settings: list[SettingResponse]


class SettingsUpdate(BaseModel):
    """Only the settings sent are changed; leave out the ones that stay as they are."""

    model_config = ConfigDict(extra="forbid")

    commission_percent: Decimal | None = None
    unpaid_order_timeout_days: Decimal | None = None
    paid_order_start_timeout_days: Decimal | None = None
    review_auto_complete_days: Decimal | None = None
    counter_evidence_business_days: Decimal | None = None
    suspension_days: Decimal | None = None
    max_listing_attachments: Decimal | None = None
    max_attachment_size_mb: Decimal | None = None

    @field_validator("*", mode="before")
    @classmethod
    def sent_values_are_numbers(cls, value: object) -> object:
        if value is None:
            raise PydanticCustomError("null_not_allowed", "Enter a number.")
        return value

    def changes(self) -> dict[str, Decimal]:
        """The sent settings, in the order the settings page lists them."""
        sent = self.model_fields_set
        return {key: getattr(self, key) for key in SPEC_BY_KEY if key in sent}


class ActorResponse(BaseModel):
    id: uuid.UUID
    display_name: str


class SettingChangeResponse(BaseModel):
    """FR-116: one audited change of a platform setting."""

    id: uuid.UUID
    key: str
    label: str
    unit: str
    old_value: str
    new_value: str
    changed_by: ActorResponse
    changed_at: datetime

    @classmethod
    def from_entry(cls, entry: AuditEntry) -> Self:
        spec = SPEC_BY_KEY.get(entry.target_id)
        return cls(
            id=entry.id,
            key=entry.target_id,
            label=spec.label if spec else entry.target_id,
            unit=spec.unit if spec else "",
            old_value=str(entry.details.get("old", "")),
            new_value=str(entry.details.get("new", "")),
            changed_by=ActorResponse(id=entry.actor.id, display_name=entry.actor.display_name),
            changed_at=entry.created_at,
        )


class PublicSettingsResponse(BaseModel):
    """The settings any client needs before it calls the API, such as upload limits."""

    commission_percent: Decimal
    max_listing_attachments: int
    max_attachment_size_mb: int

    @classmethod
    def from_settings(cls, settings: PlatformSettings) -> Self:
        return cls(
            commission_percent=settings.commission_percent,
            max_listing_attachments=settings.max_listing_attachments,
            max_attachment_size_mb=settings.max_attachment_size_mb,
        )
