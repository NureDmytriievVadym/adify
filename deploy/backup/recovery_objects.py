"""Export referenced synthetic objects to a separate archive and restore a blank S3 bucket."""

import hashlib
import json
import re
from pathlib import Path
from zipfile import ZipFile

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

ARCHIVE = Path("/drill-files/seaweedfs.zip")
MANIFEST = Path("/drill-files/fixture.json")
BUCKET = "drill-files"
LATE_KEY = "after-recovery-point"
HEADERS = ("ContentType", "ContentDisposition", "CacheControl")


def storage(host: str):
    from adify_api.core.config import get_settings

    assert host in {"object-store", "recovery-store"}
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=f"http://{host}:8333",
        aws_access_key_id=settings.r2_access_key_id.get_secret_value(),
        aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=2,
            read_timeout=4,
            retries={"total_max_attempts": 1},
        ),
    )


def keys(client) -> set[str]:
    return {
        row["Key"]
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=BUCKET)
        for row in page.get("Contents", [])
    }


def capture(expected: set[str]) -> None:
    client = storage("object-store")
    assert expected and keys(client) == expected
    records = []
    with ZipFile(ARCHIVE, "x") as archive:
        for index, key in enumerate(sorted(expected)):
            assert re.fullmatch(r"private/[a-f0-9-]{36}", key)
            result = client.get_object(Bucket=BUCKET, Key=key)
            with result["Body"] as stream:
                data = stream.read()
            entry = f"payload/{index}"
            archive.writestr(entry, data)
            records.append(
                {
                    "key": key,
                    "entry": entry,
                    "digest": hashlib.sha256(data).hexdigest(),
                    "headers": {name: result[name] for name in HEADERS if name in result},
                }
            )
        archive.writestr("manifest.json", json.dumps(records))
    ARCHIVE.with_suffix(".sha256").write_text(digest(ARCHIVE), encoding="ascii")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def restore() -> int:
    assert ARCHIVE.with_suffix(".sha256").read_text(encoding="ascii") == digest(ARCHIVE)
    client = storage("recovery-store")
    assert not keys(client), "Recovery bucket is not empty"
    with ZipFile(ARCHIVE) as archive:
        assert archive.testzip() is None
        records = json.loads(archive.read("manifest.json"))
        assert records
        for record in records:
            assert re.fullmatch(r"private/[a-f0-9-]{36}", record["key"])
            data = archive.read(record["entry"])
            assert hashlib.sha256(data).hexdigest() == record["digest"]
            client.put_object(Bucket=BUCKET, Key=record["key"], Body=data, **record["headers"])
            stored = client.get_object(Bucket=BUCKET, Key=record["key"])
            with stored["Body"] as stream:
                assert hashlib.sha256(stream.read()).hexdigest() == record["digest"]
            assert all(stored[name] == value for name, value in record["headers"].items())
    assert keys(client) == {record["key"] for record in records}
    return len(records)


def ready(host: str) -> bool:
    try:
        storage(host).head_bucket(Bucket=BUCKET)
    except (BotoCoreError, ClientError):
        return False
    return True
