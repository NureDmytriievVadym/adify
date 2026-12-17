"""Collect local service observations without exposing the Docker socket."""

import argparse
import base64
import ctypes
import hashlib
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

SERVICES = ("frontend", "backend", "caddy", "postgres", "redis", "object-store", "backup")
MONITORING = ("grafana", "prometheus", "blackbox", "textfile", "alertmanager")
BYTE_UNITS = {"B": 1, "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}
BACKUP_NAME = re.compile(r"adify-(\d{8}T\d{6}Z)-[a-zA-Z0-9]{8}")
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
            timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip()


def bytes_from_docker(value: str) -> float:
    number, unit = re.fullmatch(r"([\d.]+)\s*([A-Za-z]+)", value.strip()).groups()
    return float(number) * BYTE_UNITS[unit]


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
            with sock.makefile("rb") as stream:
                status = stream.readline(4096).split()
                if len(status) < 2 or status[1] != b"101":
                    return False
                for _ in range(32):
                    line = stream.readline(4096)
                    if line in (b"\r\n", b""):
                        break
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
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project) or not re.fullmatch(
        r"https://(?:localhost|127\.0\.0\.1)(?::[0-9]+)?", args.origin
    ):
        parser.error("Use the existing Compose project and its local HTTPS origin.")
    tls = ssl.create_default_context(cafile=str(args.ca))
    args.output.mkdir(parents=True, exist_ok=True)
    pending = args.output / ".adify.tmp"
    published = args.output / "adify.prom"
    while True:
        start = time.monotonic()
        lines = collect(args.project, args.origin, tls, args.output)
        snapshot = "\n".join(lines) + "\n"
        pending.write_bytes(snapshot.encode("ascii"))
        pending.replace(published)
        journal_sample(args.output / "operations", lines, datetime.now(UTC))
        if args.once:
            break
        time.sleep(max(0, 60 - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
