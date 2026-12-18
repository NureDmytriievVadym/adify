import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class PlatformResponse(BaseModel):
    key: str
    name: str


class ConnectionStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: str = Field(max_length=20)
    # FR-074: the account this connection replaces once the new one is verified.
    replace_id: uuid.UUID | None = None


class ConnectionStartResponse(BaseModel):
    authorize_url: str


class ConnectionComplete(BaseModel):
    """The query parameters the platform sent back to the callback page."""

    model_config = ConfigDict(extra="forbid")
    state: str = Field(max_length=4096)
    code: str | None = Field(default=None, max_length=4096)
    error: str | None = Field(default=None, max_length=200)


class SocialAccountResponse(BaseModel):
    """FR-072: who owns the account, with no audience or performance figures."""

    id: uuid.UUID
    platform: str
    platform_name: str
    handle: str | None
    display_name: str | None
    profile_url: str | None
    verified_at: datetime
    created_at: datetime


class ConnectionCompleteResponse(BaseModel):
    account: SocialAccountResponse
    replaced: bool
