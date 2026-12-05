"""Globale IP-basierte Rate-Limit-Middleware fuer alle API-Endpunkte.

Schuetzt Authentifizierung, API-Routen und Scheduler vor Brute-Force- und
Burst-Anfragen auf Middleware-Ebene, bevor Datenbank-Abfragen ausgefuehrt werden.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", "testclient"})
_EXEMPT_PREFIXES = ("/api/v1/health", "/api/v1/ws", "/api/v1/metrics")


class GlobalRateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-Window Rate-Limiter pro Client-IP mit begrenztem Speicher (LRU)."""

    def __init__(
        self,
        app,
        *,
        requests_per_minute: int | None = None,
        window_seconds: int = 60,
        max_tracked_ips: int = 4096,
        include_loopback: bool | None = None,
    ) -> None:
        super().__init__(app)
        if requests_per_minute is None:
            raw_limit = os.environ.get("PRINTLAB_GLOBAL_RATE_LIMIT_PER_MIN", "600")
            try:
                requests_per_minute = max(0, int(raw_limit))
            except ValueError:
                requests_per_minute = 600
        self.requests_per_minute = max(0, requests_per_minute)
        self.window_seconds = max(1, window_seconds)
        self.max_tracked_ips = max(64, max_tracked_ips)
        if include_loopback is None:
            include_loopback = os.environ.get("PRINTLAB_RATE_LIMIT_INCLUDE_LOOPBACK", "0") == "1"
        self.include_loopback = include_loopback
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _client_ip(self, request: Request) -> str:
        if request.client and request.client.host:
            return request.client.host.strip()
        return "unknown"

    def _is_exempt(self, path: str, client_ip: str) -> bool:
        if self.requests_per_minute <= 0:
            return True
        if not path.startswith("/api/"):
            return True
        if any(path.startswith(prefix) for prefix in _EXEMPT_PREFIXES):
            return True
        return not self.include_loopback and client_ip in _LOOPBACK_HOSTS

    def _check_and_record(self, client_ip: str, now: float) -> tuple[bool, int, int]:
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits.get(client_ip)
            if bucket is None:
                bucket = deque()
                self._hits[client_ip] = bucket
                if len(self._hits) > self.max_tracked_ips:
                    self._hits.popitem(last=False)
            else:
                self._hits.move_to_end(client_ip)

            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.requests_per_minute:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                return False, 0, retry_after

            bucket.append(now)
            remaining = max(0, self.requests_per_minute - len(bucket))
            return True, remaining, 0

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        client_ip = self._client_ip(request)
        if self._is_exempt(path, client_ip):
            return await call_next(request)

        allowed, remaining, retry_after = self._check_and_record(client_ip, time.monotonic())
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please slow down."},
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(self.requests_per_minute),
                    "X-RateLimit-Remaining": "0",
                },
            )

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.requests_per_minute)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
