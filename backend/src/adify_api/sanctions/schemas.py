import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

from adify_api.accounts.models import Account, AccountRole, AccountStatus
from adify_api.sanctions.models import AccountSanction, SanctionKind

Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class SanctionCreate(BaseModel):
    """Why the moderator takes this step; for a reinstatement, the appeal outcome."""

    model_config = ConfigDict(extra="forbid")

    reason: Reason


class SanctionResponse(BaseModel):
    id: uuid.UUID
    kind: SanctionKind
    reason: str
    ends_at: datetime | None
    created_by: str
    created_at: datetime

    @classmethod
    def from_sanction(cls, sanction: AccountSanction) -> "SanctionResponse":
        return cls(
            id=sanction.id,
            kind=sanction.kind,
            reason=sanction.reason,
            ends_at=sanction.ends_at,
            created_by=sanction.created_by.display_name,
            created_at=sanction.created_at,
        )


class WarningResponse(BaseModel):
    """FR-067: a warning as its owner sees it, without the moderator's name."""

    id: uuid.UUID
    reason: str
    created_at: datetime


class ModeratedAccount(BaseModel):
    id: uuid.UUID
    display_name: str
    email: str
    phone: str
    role: AccountRole
    # A suspension whose time is up shows as active, as it is at the next sign-in.
    status: AccountStatus
    suspended_until: datetime | None
    created_at: datetime

    @classmethod
    def from_account(cls, account: Account, now: datetime) -> "ModeratedAccount":
        served = account.suspension_served(now)
        return cls(
            id=account.id,
            display_name=account.display_name,
            email=account.email,
            phone=account.phone,
            role=account.role,
            status=AccountStatus.ACTIVE if served else account.status,
            suspended_until=None if served else account.suspended_until,
            created_at=account.created_at,
        )


class ModeratedAccountDetail(ModeratedAccount):
    # Every moderation step, the newest first.
    history: list[SanctionResponse]
