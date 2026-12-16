import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WebsiteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # A bare domain or a pasted address; the service keeps only the host name.
    domain: str = Field(max_length=2048)


class WebsiteResponse(BaseModel):
    id: uuid.UUID
    domain: str
    status: str
    txt_record_name: str
    txt_record_value: str
    token_expires_at: datetime
    token_expired: bool
    verified_at: datetime | None
    last_checked_at: datetime | None
    last_check_result: str | None
    created_at: datetime
