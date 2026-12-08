import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, EmailStr, StringConstraints, field_validator

from adify_api.accounts.models import Account, AccountRole, AccountStatus
from adify_api.accounts.schemas import Password, normalize_phone

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class StaffCreate(BaseModel):
    """FR-109, FR-111: an administrator creates a moderator or another administrator.

    Staff accounts never come from public registration. The administrator sets an initial
    password and can email a reset link after the account exists.
    """

    model_config = ConfigDict(extra="forbid")

    display_name: DisplayName
    email: EmailStr
    phone: str
    role: Literal["moderator", "administrator"]
    password: Password

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("phone")
    @classmethod
    def ukrainian_phone(cls, value: str) -> str:
        return normalize_phone(value)


class StaffAccountResponse(BaseModel):
    """A staff account as an administrator sees it, including its deactivation state."""

    id: uuid.UUID
    display_name: str
    email: str
    phone: str
    role: AccountRole
    status: AccountStatus
    created_at: datetime
    last_login_at: datetime | None
    deactivated_at: datetime | None
    # FR-112: the only active administrator; the panel disables its Deactivate action.
    last_active_administrator: bool = False

    @classmethod
    def from_account(cls, account: Account, *, last_active_administrator: bool = False) -> Self:
        return cls(
            id=account.id,
            display_name=account.display_name,
            email=account.email,
            phone=account.phone,
            role=account.role,
            status=account.status,
            created_at=account.created_at,
            last_login_at=account.last_login_at,
            deactivated_at=account.deactivated_at,
            last_active_administrator=last_active_administrator,
        )


class StaffChangeResponse(BaseModel):
    """FR-116: one staff-account action, kept in the audit log indefinitely."""

    id: uuid.UUID
    action: str
    target_id: str
    display_name: str
    role: str
    changed_by: str
    changed_at: datetime

    @classmethod
    def from_entry(cls, entry) -> Self:
        details = entry.details.get("new") or entry.details
        return cls(
            id=entry.id,
            action=entry.action,
            target_id=entry.target_id,
            display_name=str(details.get("display_name", "")),
            role=str(details.get("role", "")),
            changed_by=entry.actor.display_name,
            changed_at=entry.created_at,
        )
