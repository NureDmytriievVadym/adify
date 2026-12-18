"""Write a private Prometheus snapshot for the single-worker deployment."""

import asyncio
import logging
from collections import Counter
from pathlib import Path
from time import perf_counter

from starlette.types import ASGIApp, Message, Receive, Scope, Send

BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0)
HISTOGRAM = "adify_http_request_duration_seconds"
logger = logging.getLogger(__name__)


class HttpMetrics:
    def __init__(self, path: Path):
        self.path = path
        self.requests: Counter[str] = Counter({f"{status}xx": 0 for status in range(1, 6)})
        self.buckets = [0] * len(BUCKETS)
        self.seconds = 0.0

    def observe(self, status: int, seconds: float) -> None:
        self.requests[f"{status // 100}xx"] += 1
        self.seconds += seconds
        for index, bound in enumerate(BUCKETS):
            if seconds <= bound:
                self.buckets[index] += 1

    def render(self) -> str:
        count = self.requests.total()
        return "\n".join(
            [
                "# TYPE adify_http_requests_total counter",
                *(
                    f'adify_http_requests_total{{status_class="{status}"}} {value}'
                    for status, value in self.requests.items()
                ),
                f"# TYPE {HISTOGRAM} histogram",
                *(
                    f'{HISTOGRAM}_bucket{{le="{bound:g}"}} {value}'
                    for bound, value in zip(BUCKETS, self.buckets, strict=True)
                ),
                f'{HISTOGRAM}_bucket{{le="+Inf"}} {count}',
                f"{HISTOGRAM}_sum {self.seconds}",
                f"{HISTOGRAM}_count {count}",
                "",
            ]
        )

    def write(self, snapshot: str) -> None:
        pending = self.path.with_suffix(".tmp")
        pending.write_text(snapshot, encoding="ascii")
        pending.replace(self.path)

    async def publish(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.write, self.render())
            except OSError:
                logger.warning("Could not publish HTTP metrics snapshot")
            await asyncio.sleep(5)


class HttpMetricsMiddleware:
    def __init__(self, app: ASGIApp, metrics: HttpMetrics):
        self.app = app
        self.metrics = metrics

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/v1/"):
            await self.app(scope, receive, send)
            return

        started = perf_counter()
        status = 500
        recorded = False

        async def measure(message: Message) -> None:
            nonlocal status, recorded
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                self.metrics.observe(status, perf_counter() - started)
                recorded = True

        try:
            await self.app(scope, receive, measure)
        finally:
            if not recorded:
                self.metrics.observe(status, perf_counter() - started)
