"""Keep the sampler alive without giving a container access to Docker."""

import argparse
import logging
import signal
import subprocess
import sys
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from collect import output_lock


def supervise(command: list[str], snapshot: Path, timeout: float, poll: float = 3) -> None:
    log = logging.getLogger(__name__)
    while True:
        with subprocess.Popen(command, stdin=subprocess.PIPE) as worker:
            log.info("Sampler worker started (PID %s)", worker.pid)
            last_progress = time.monotonic()
            previous = snapshot.stat().st_mtime_ns if snapshot.exists() else None
            try:
                while (code := worker.poll()) is None:
                    try:
                        current = snapshot.stat().st_mtime_ns
                    except OSError:
                        current = None
                    if current is not None and current != previous:
                        previous = current
                        last_progress = time.monotonic()
                    if time.monotonic() - last_progress >= timeout:
                        log.warning("Sampler stopped publishing; terminating PID %s", worker.pid)
                        break
                    time.sleep(poll)
                if code is not None:
                    log.warning("Sampler exited (status %s)", code)
            finally:
                if worker.poll() is None:
                    worker.kill()
                    worker.wait()
        time.sleep(poll)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    args, forwarded = parser.parse_known_args()
    if "--once" in forwarded or "--output" in forwarded:
        parser.error("Run one-shot checks directly through collect.py")
    args.output.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            RotatingFileHandler(
                args.output / "supervisor.log",
                maxBytes=1024 * 1024,
                backupCount=2,
                encoding="utf-8",
            )
        ],
    )
    signal.signal(signal.SIGTERM, stop)
    command = [
        sys.executable,
        str(Path(__file__).with_name("collect.py")),
        "--supervised",
        "--output",
        str(args.output),
        *forwarded,
    ]
    with output_lock(args.output / ".supervisor.lock"):
        supervise(command, args.output / "adify.prom", timeout=125)


def stop(_signum, _frame) -> None:
    raise SystemExit(0)


if __name__ == "__main__":
    main()
