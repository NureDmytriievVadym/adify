"""Collect local service observations without exposing the Docker socket."""

import argparse
import base64
import ctypes
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from logging.handlers import RotatingFileHandler
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

SERVICES = ("frontend", "backend", "caddy", "postgres", "redis", "object-store", "backup")
MONITORING = ("grafana", "prometheus", "blackbox", "textfile", "alertmanager")
BYTE_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}
BACKUP_NAME = re.compile(r"adify-(\d{8}T\d{6}Z)-[a-zA-Z0-9]{8}")
logger = logging.getLogger(__name__)
R2_CHECK = """
from contextlib import closing
from urllib.parse import urlsplit
import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from adify_api.core.config import get_settings

s = get_settings()
endpoint = urlsplit(s.r2_endpoint_url)
if (endpoint.scheme != "https"
    or not (endpoint.hostname or "").endswith(".r2.cloudflarestorage.com")
    or not all((s.r2_bucket, s.r2_access_key_id.get_secret_value(),
                s.r2_secret_access_key.get_secret_value()))):
    print("unknown")
    raise SystemExit

try:
    with closing(boto3.client(
        "s3", endpoint_url=s.r2_endpoint_url, region_name="auto",
        aws_access_key_id=s.r2_access_key_id.get_secret_value(),
        aws_secret_access_key=s.r2_secret_access_key.get_secret_value(),
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=2, read_timeout=3,
                      retries={"total_max_attempts": 1}),
    )) as client:
        client.head_bucket(Bucket=s.r2_bucket)
except (BotoCoreError, ClientError):
    print("down")
else:
    print("up")
"""
HTTP_LINE = re.compile(
    r"(?:adify_http_requests_total\{status_class=\"[1-5]xx\"\}|"
    r"adify_http_request_duration_seconds_(?:bucket\{le=\"(?:[\d.]+|\+Inf)\"\}|sum|count)) "
    r"[\d.eE+-]+"
)
JOURNAL_FIELDS = re.compile(
    r'(adify_dependency_up\{component="(?:postgresql|redis|seaweedfs|socketio_wss)"\}'
    r'|adify_http_requests_total\{status_class="[1-5]xx"\}'
    r"|adify_backup_recent|adify_backup_last_success_timestamp_seconds) ([0-9]+(?:\.[0-9]+)?)"
)


def journal_sample(directory: Path, lines: list[str], now: datetime) -> None:
    """Retain at most one allowlisted observation per UTC minute."""
    directory.mkdir(parents=True, exist_ok=True)
    minute = now.replace(second=0, microsecond=0).isoformat()
    today = directory / f"adify-operations-{now:%Y-%m-%d}.jsonl"
    if today.exists():
        with today.open("rb") as existing:
            existing.seek(max(0, today.stat().st_size - 4096))
            last = existing.read().splitlines()
        if last and minute.encode("ascii") in last[-1]:
            return
    measurements = {
        match[1]: float(match[2]) for line in lines if (match := JOURNAL_FIELDS.fullmatch(line))
    }
    with today.open("ab") as target:
        entry = {"utc_minute": minute, "observations": measurements}
        target.write((json.dumps(entry, separators=(",", ":")) + "\n").encode("ascii"))
    cutoff = (now.date() - timedelta(days=30)).isoformat()
    for old in directory.glob("adify-operations-????-??-??.jsonl"):
        match = re.fullmatch(r"adify-operations-(\d{4}-\d{2}-\d{2})\.jsonl", old.name)
        if match and not old.is_symlink() and match[1] < cutoff:
            old.unlink(missing_ok=True)


def windows_available_memory() -> int | None:
    if os.name != "nt":
        return None
    layout = struct.Struct("<II7Q")
    status = ctypes.create_string_buffer(layout.pack(layout.size, 0, *([0] * 7)))
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    return layout.unpack_from(status.raw)[3]


def docker(*args: str) -> str | None:
    try:
        result = subprocess.run(
            ["docker", *args],
            check=True,
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


def bytes_from_docker(value: str) -> float:
    number, unit = re.fullmatch(r"([\d.]+)\s*([A-Za-z]+)", value.strip()).groups()
    return float(number) * BYTE_UNITS[unit]


@contextmanager
def output_lock(path: Path):
    """Keep one process per output directory even after an unclean exit."""
    with path.open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise SystemExit("Another process already owns the monitoring directory.") from error
        yield


def publish_textfile(destination: Path, content: bytes) -> None:
    pending = destination.with_name(f".{destination.stem}.tmp")
    pending.write_bytes(content)
    for attempt in range(6):
        try:
            pending.replace(destination)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.2)


def r2_loop(args: argparse.Namespace) -> None:
    failures = 0
    while True:
        start = time.monotonic()
        result = (
            docker("exec", f"{args.project}-backend-1", "python", "-c", R2_CHECK)
            if args.r2_enabled
            else "disabled"
        )
        state = {"disabled": -1, "down": 0, "up": 1}.get(result, 2)
        failures = min(3, failures + 1) if state == 0 else 0
        try:
            publish_textfile(
                args.output / "r2.prom",
                (
                    f"adify_r2_status {state}\n"
                    f"adify_r2_consecutive_failures {failures}\n"
                    f"adify_r2_observed_timestamp_seconds {time.time():.3f}\n"
                ).encode("ascii"),
            )
        except OSError as error:
            logger.warning("R2 snapshot publication failed (%s)", type(error).__name__)
            if args.once:
                raise
        if args.once:
            return
        time.sleep(max(0, args.r2_interval - (time.monotonic() - start)))


def wss_probe(origin: str, context: ssl.SSLContext) -> bool:
    endpoint = urlsplit(origin)
    nonce = base64.b64encode(os.urandom(16)).decode()
    accept = base64.b64encode(
        hashlib.sha1((nonce + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
    ).decode()
    try:
        with (
            socket.create_connection((endpoint.hostname, endpoint.port or 443), timeout=4) as tcp,
            context.wrap_socket(tcp, server_hostname=endpoint.hostname) as sock,
        ):
            sock.sendall(
                (
                    "GET /socket.io/?EIO=4&transport=websocket HTTP/1.1\r\n"
                    f"Host: {endpoint.netloc}\r\nOrigin: {origin}\r\n"
                    "Upgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {nonce}\r\nSec-WebSocket-Version: 13\r\n\r\n"
                ).encode("ascii")
            )
            deadline = time.monotonic() + 4
            response = bytearray()
            while b"\r\n\r\n" not in response and len(response) < 16_384:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                sock.settimeout(remaining)
                chunk = sock.recv(4096)
                if not chunk:
                    return False
                response.extend(chunk)
            headers, separator, _ = response.partition(b"\r\n\r\n")
            if not separator:
                return False
            status, *fields = headers.split(b"\r\n")
            if status.split()[1:2] != [b"101"]:
                return False
            for line in fields:
                key, _, value = line.partition(b":")
                if key.lower() == b"sec-websocket-accept":
                    return value.strip().decode("ascii") == accept
    except (OSError, UnicodeError):
        return False
    return False


def backup_metrics(container: str, now: float) -> list[str]:
    output = docker(
        "exec",
        container,
        "sh",
        "-c",
        "test -r /backups && test -x /backups || exit 1; for d in /backups/adify-*; do "
        'if [ -s "$d/database.dump" ] && [ -s "$d/sha256" ]; then basename "$d"; fi; done',
    )
    if output is None:
        return []
    timestamps = [
        datetime.strptime(match[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).timestamp()
        for name in output.splitlines()
        if (match := BACKUP_NAME.fullmatch(name))
    ]
    if not timestamps:
        return ["adify_backup_recent 0"]
    latest = max(timestamps)
    return [
        f"adify_backup_last_success_timestamp_seconds {latest}",
        f"adify_backup_recent {int(0 <= now - latest <= 86400)}",
    ]


def collect(project: str, origin: str, tls: ssl.SSLContext, directory: Path) -> list[str]:
    containers = {f"{project}-{name}-1": name for name in SERVICES}
    containers.update({f"adify-monitoring-{name}-1": name for name in MONITORING})
    running = docker("ps", "--format", "{{.Names}}")
    configured = set((docker("ps", "-a", "--format", "{{.Names}}") or "").splitlines())
    now = time.time()
    lines = [f"adify_collector_timestamp_seconds {now}"]
    present = sorted(set(containers).intersection((running or "").splitlines()))
    if present:
        stats = docker("stats", "--no-stream", "--format", "{{json .}}", *present)
        for line in (stats or "").splitlines():
            try:
                entry = json.loads(line)
                name = containers[entry["Name"]]
                cpu = float(entry["CPUPerc"].rstrip("%"))
                used, limit = entry["MemUsage"].split(" / ")
                memory = bytes_from_docker(used)
                capacity = bytes_from_docker(limit)
            except (AttributeError, KeyError, ValueError):
                continue
            lines.extend(
                [
                    f'adify_container_cpu_percent{{component="{name}"}} {cpu}',
                    f'adify_container_memory_bytes{{component="{name}"}} {memory}',
                    f'adify_container_memory_limit_bytes{{component="{name}"}} {capacity}',
                ]
            )
    disk = shutil.disk_usage(directory)
    if (memory_available := windows_available_memory()) is not None:
        lines.append(f"adify_host_memory_available_bytes {memory_available}")
    lines.extend(
        [
            f'adify_disk_used_bytes{{filesystem="monitoring_host"}} {disk.used}',
            f'adify_disk_total_bytes{{filesystem="monitoring_host"}} {disk.total}',
        ]
    )
    backend = f"{project}-backend-1"
    if backend in present:
        snapshot = docker(
            "exec",
            backend,
            "sh",
            "-c",
            'p=/tmp/adify-http-metrics.prom; test -f "$p" && '
            'test "$(($(date +%s)-$(stat -c %Y "$p")))" -lt 30 && cat "$p"',
        )
        if snapshot and all(
            line.startswith("# TYPE adify_http_") or HTTP_LINE.fullmatch(line)
            for line in snapshot.splitlines()
        ):
            lines.extend(snapshot.splitlines())
    postgres = f"{project}-postgres-1"
    if postgres in present:
        result = docker(
            "exec",
            postgres,
            "sh",
            "-c",
            'psql -X -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Atqc "SELECT 1"',
        )
        lines.append(f'adify_dependency_up{{component="postgresql"}} {int(result == "1")}')
    elif running is not None and postgres in configured:
        lines.append('adify_dependency_up{component="postgresql"} 0')
    redis = f"{project}-redis-1"
    if redis in present:
        pong = docker("exec", redis, "redis-cli", "PING")
        lines.append(f'adify_dependency_up{{component="redis"}} {int(pong == "PONG")}')
    elif running is not None and redis in configured:
        lines.append('adify_dependency_up{component="redis"} 0')
    store = f"{project}-object-store-1"
    if store in present:
        healthy = docker(
            "exec",
            store,
            "wget",
            "-q",
            "-T",
            "4",
            "-O",
            "/dev/null",
            "http://127.0.0.1:9333/cluster/healthz",
        )
        lines.append(f'adify_dependency_up{{component="seaweedfs"}} {int(healthy is not None)}')
    elif running is not None and store in configured:
        lines.append('adify_dependency_up{component="seaweedfs"} 0')
    for container, path, name in (
        (postgres, "/var/lib/postgresql", "postgresql"),
        (store, "/data", "seaweedfs"),
    ):
        if container in present:
            output = docker("exec", container, "df", "-Pk", path)
            if (
                output
                and len(fields := output.splitlines()[-1].split()) >= 3
                and all(item.isdigit() for item in fields[1:3])
            ):
                total, used = (int(item) * 1024 for item in fields[1:3])
                lines.extend(
                    [
                        f'adify_disk_used_bytes{{filesystem="{name}"}} {used}',
                        f'adify_disk_total_bytes{{filesystem="{name}"}} {total}',
                    ]
                )
    lines.append(f'adify_dependency_up{{component="socketio_wss"}} {int(wss_probe(origin, tls))}')
    backup = f"{project}-backup-1"
    if backup in present:
        lines.extend(backup_metrics(backup, now))
    return lines


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--ca", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--supervised", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--r2-enabled", action="store_true")
    parser.add_argument(
        "--r2-interval",
        type=int,
        choices=range(15, 61),
        default=60,
        metavar="SECONDS",
        help="R2 check interval from 15 to 60 seconds",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project) or not re.fullmatch(
        r"https://(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", args.origin
    ):
        parser.error("Use the existing Compose project and its local HTTPS origin.")
    tls = ssl.create_default_context(cafile=str(args.ca))
    args.output.mkdir(parents=True, exist_ok=True)
    with output_lock(args.output / ".collector.lock"):
        run(args, tls)


def run(args: argparse.Namespace, tls: ssl.SSLContext) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            RotatingFileHandler(
                args.output / "collector.log", maxBytes=1024 * 1024, backupCount=2, encoding="utf-8"
            )
        ],
    )
    logger.info("Sampler started (R2 %s)", "enabled" if args.r2_enabled else "disabled")
    if args.supervised:
        Thread(target=watch_supervisor, daemon=True).start()
    if args.once:
        r2_loop(args)
    else:
        Thread(target=r2_loop, args=(args,), daemon=True).start()
    while True:
        start = time.monotonic()
        lines = collect(args.project, args.origin, tls, args.output)
        snapshot = "\n".join(lines) + "\n"
        try:
            publish_textfile(args.output / "adify.prom", snapshot.encode("ascii"))
            journal_sample(args.output / "operations", lines, datetime.now(UTC))
        except OSError as error:
            logger.warning(
                "Operational snapshot or journal write failed (%s)", type(error).__name__
            )
            if args.once:
                raise
        if args.once:
            break
        time.sleep(max(0, 60 - (time.monotonic() - start)))


def watch_supervisor() -> None:
    """The supervisor owns the write end until it exits."""
    if sys.stdin is not None:
        try:
            sys.stdin.buffer.read(1)
        except OSError:
            pass
    os._exit(1)


if __name__ == "__main__":
    main()
