from base64 import urlsafe_b64encode
from uuid import UUID


def compact_uuid(value: UUID) -> str:
    return urlsafe_b64encode(value.bytes).decode("ascii").rstrip("=")
