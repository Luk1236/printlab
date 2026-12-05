"""Verteilter Slicer-Worker-Pool mit Latenz-Sortierung und Circuit-Breaker.

Erlaubt es, zusaetzliche LAN-Slicer-Nodes ueber ``SLICER_WORKER_URLS`` (komma- oder
semikolonsepariert) einzubinden. So kann ein schneller PC/Server im LAN schwere
OrcaSlicer-Auftraege fuer einen Raspberry Pi uebernehmen, inklusive automatischem
Failover bei Nichterreichbarkeit.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from typing import Any


@dataclass
class WorkerStats:
    url: str
    healthy: bool = True
    consecutive_failures: int = 0
    avg_latency_ms: float = 0.0
    total_requests: int = 0
    total_failures: int = 0
    cooldown_until: float = 0.0
    last_error: str | None = None


class SlicerWorkerPool:
    """Verwaltet Slicer-Sidecar-Worker inkl. Health, EWMA-Latenz und Cooldown."""

    def __init__(
        self,
        *,
        failure_threshold: int = 2,
        cooldown_seconds: float = 60.0,
    ) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = max(1.0, cooldown_seconds)
        self._stats: dict[str, WorkerStats] = {}
        self._lock = threading.Lock()

    @staticmethod
    def configured_worker_urls(primary_url: str | None = None) -> list[str]:
        urls: list[str] = []
        raw_env = os.environ.get("SLICER_WORKER_URLS", "")
        candidates: list[str] = []
        if primary_url:
            candidates.append(primary_url)
        for token in raw_env.replace(";", ",").split(","):
            clean = token.strip()
            if clean:
                candidates.append(clean)

        seen: set[str] = set()
        for url in candidates:
            norm = url.strip().rstrip("/")
            if norm and norm not in seen:
                seen.add(norm)
                urls.append(norm)
        return urls

    def _get_or_create(self, url: str) -> WorkerStats:
        st = self._stats.get(url)
        if st is None:
            st = WorkerStats(url=url)
            self._stats[url] = st
        return st

    def ordered_candidates(
        self,
        primary_url: str | None = None,
        *,
        now: float | None = None,
    ) -> list[str]:
        urls = self.configured_worker_urls(primary_url)
        if len(urls) <= 1:
            return urls

        ts = time.monotonic() if now is None else now
        healthy: list[tuple[int, float, int, str]] = []
        cooled_down: list[tuple[float, int, str]] = []

        with self._lock:
            for idx, url in enumerate(urls):
                st = self._get_or_create(url)
                if not st.healthy and ts >= st.cooldown_until:
                    # Cooldown abgelaufen -> Worker bekommt wieder eine Chance (half-open)
                    st.healthy = True
                if st.healthy:
                    # Ungemessene Worker (0ms) bevorzugen zuerst nach Eingabereihenfolge,
                    # gemessene Worker nach niedrigster Latenz sortieren.
                    latency_rank = st.avg_latency_ms if st.avg_latency_ms > 0 else float(idx) * 0.01
                    healthy.append((0 if st.avg_latency_ms > 0 else 1, latency_rank, idx, url))
                else:
                    cooled_down.append((st.cooldown_until, idx, url))

        healthy.sort(key=lambda item: (item[0], item[1], item[2]))
        cooled_down.sort(key=lambda item: (item[0], item[1]))
        return [item[3] for item in healthy] + [item[2] for item in cooled_down]

    def record_success(self, url: str, latency_ms: float) -> None:
        norm = url.strip().rstrip("/")
        if not norm:
            return
        lat = max(0.1, float(latency_ms))
        with self._lock:
            st = self._get_or_create(norm)
            st.healthy = True
            st.consecutive_failures = 0
            st.cooldown_until = 0.0
            st.last_error = None
            st.total_requests += 1
            if st.avg_latency_ms <= 0:
                st.avg_latency_ms = round(lat, 2)
            else:
                st.avg_latency_ms = round((st.avg_latency_ms * 0.7) + (lat * 0.3), 2)

    def record_failure(self, url: str, error: str, *, now: float | None = None) -> None:
        norm = url.strip().rstrip("/")
        if not norm:
            return
        ts = time.monotonic() if now is None else now
        with self._lock:
            st = self._get_or_create(norm)
            st.consecutive_failures += 1
            st.total_failures += 1
            st.total_requests += 1
            st.last_error = str(error)[:240]
            if st.consecutive_failures >= self.failure_threshold:
                st.healthy = False
                st.cooldown_until = ts + self.cooldown_seconds

    def snapshot(self, primary_url: str | None = None, *, now: float | None = None) -> list[dict[str, Any]]:
        urls = self.configured_worker_urls(primary_url)
        ts = time.monotonic() if now is None else now
        out: list[dict[str, Any]] = []
        with self._lock:
            for url in urls:
                st = self._get_or_create(url)
                in_cooldown = (not st.healthy) and ts < st.cooldown_until
                out.append(
                    {
                        "url": st.url,
                        "healthy": st.healthy or not in_cooldown,
                        "in_cooldown": in_cooldown,
                        "consecutive_failures": st.consecutive_failures,
                        "avg_latency_ms": st.avg_latency_ms,
                        "total_requests": st.total_requests,
                        "total_failures": st.total_failures,
                        "last_error": st.last_error,
                    }
                )
        return out


default_worker_pool = SlicerWorkerPool()
