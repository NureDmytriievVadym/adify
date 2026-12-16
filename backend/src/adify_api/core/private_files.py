import asyncio
import logging
import uuid
from contextlib import closing
from functools import lru_cache
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from pydantic import SecretStr

from adify_api.core import storage
from adify_api.core.config import get_settings

logger = logging.getLogger(__name__)
NO_STORE = "private, no-store"


class PrivateStorageUnavailable(Exception):
    """The client gets a generic error without URLs, credentials, or S3 response details."""


@lru_cache
def _client(endpoint: str, access_key: SecretStr, secret_key: SecretStr):
    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        region_name="auto",
        aws_access_key_id=access_key.get_secret_value(),
        aws_secret_access_key=secret_key.get_secret_value(),
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=3,
            read_timeout=15,
            retries={"mode": "standard", "total_max_attempts": 3},
        ),
    )


def _legacy_key(key: str | None) -> bool:
    return bool(get_settings().r2_legacy_bucket and key and key.startswith("private/"))


def _r2(*, for_browser: bool = False, key: str | None = None):
    settings = get_settings()
    if not settings.r2_bucket:
        raise PrivateStorageUnavailable
    if _legacy_key(key):
        return _client(
            settings.r2_legacy_endpoint_url,
            settings.r2_legacy_access_key_id,
            settings.r2_legacy_secret_access_key,
        )
    endpoint = settings.r2_endpoint_url
    if for_browser and settings.r2_public_endpoint_url:
        endpoint = settings.r2_public_endpoint_url
    return _client(endpoint, settings.r2_access_key_id, settings.r2_secret_access_key)


def _bucket(key: str) -> str:
    settings = get_settings()
    return settings.r2_legacy_bucket if _legacy_key(key) else settings.r2_bucket


async def save(
    file_id: uuid.UUID, data: bytes, filename: str, content_type: str | None
) -> str | None:
    settings = get_settings()
    if not settings.r2_bucket:
        await storage.save(file_id, data)
        return None

    prefix = "r2" if settings.r2_legacy_bucket else "private"
    key = f"{prefix}/{file_id}"
    try:
        await asyncio.to_thread(
            _r2().put_object,
            Bucket=settings.r2_bucket,
            Key=key,
            Body=data,
            ContentType=content_type or "application/octet-stream",
            ContentDisposition=f"attachment; filename*=UTF-8''{quote(filename, safe='')}",
            CacheControl=NO_STORE,
        )
    except (BotoCoreError, ClientError):
        # A timeout can occur after S3 received this new, uncommitted object.
        await discard([(file_id, key)])
        logger.warning("Private file upload failed for %s", file_id)
        raise PrivateStorageUnavailable from None
    return key


async def discard(files: list[tuple[uuid.UUID, str | None]]) -> None:
    """Best-effort cleanup for files known to have no committed database row."""
    for file_id, key in files:
        try:
            if key is None:
                await storage.remove(file_id)
            else:
                await asyncio.to_thread(_r2(key=key).delete_object, Bucket=_bucket(key), Key=key)
        except (OSError, BotoCoreError, ClientError, PrivateStorageUnavailable):
            logger.warning("Could not clean up uncommitted private file %s", file_id)


def _read_r2(key: str) -> bytes:
    stored = _r2(key=key).get_object(Bucket=_bucket(key), Key=key)
    with closing(stored["Body"]) as body:
        return body.read()


async def read(file_id: uuid.UUID, key: str | None) -> bytes | None:
    if key is None:
        try:
            return await asyncio.to_thread(storage.path_of(file_id).read_bytes)
        except FileNotFoundError:
            return None
    try:
        return await asyncio.to_thread(_read_r2, key)
    except ClientError as error:
        if error.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise PrivateStorageUnavailable from None
    except BotoCoreError:
        raise PrivateStorageUnavailable from None


def signed_url(key: str) -> str:
    settings = get_settings()
    try:
        return _r2(for_browser=True, key=key).generate_presigned_url(
            "get_object",
            Params={"Bucket": _bucket(key), "Key": key},
            ExpiresIn=settings.r2_signed_url_ttl_seconds,
        )
    except (BotoCoreError, ClientError):
        raise PrivateStorageUnavailable from None
