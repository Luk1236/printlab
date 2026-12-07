"""Warten, bis eine feste Bind-Adresse am Gerät anliegt.

Beim Booten startet PrintLab oft, bevor WLAN/DHCP die Adresse vergeben hat. Ein virtueller Drucker mit fester bind_ip
scheitert dann auf allen Ports mit ``[Errno 99] Cannot assign requested address`` und bleibt aus, bis man ihn von Hand
neu schaltet.
"""

from __future__ import annotations

import asyncio
import socket
import time
from collections.abc import Iterable

_WILDCARDS = {"", "0.0.0.0", "::"}  # nosec B104 - nur Vergleich, kein Bind


def bind_ip_available(ip: str) -> bool:
    """True, wenn auf ``ip`` gebunden werden kann (Wildcard-Adressen gelten immer als verfügbar)."""
    if ip in _WILDCARDS:
        return True
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.bind((ip, 0))
    except OSError:
        return False
    return True


async def wait_for_bind_ips(ips: Iterable[str], timeout: float, interval: float) -> set[str]:
    """Wartet höchstens ``timeout`` Sekunden und liefert die Adressen, die in der Zeit verfügbar wurden."""
    wanted = set(ips)
    pending = {ip for ip in wanted if not bind_ip_available(ip)}
    ready = wanted - pending
    deadline = time.monotonic() + timeout
    while pending and time.monotonic() < deadline:
        await asyncio.sleep(interval)
        now_ready = {ip for ip in pending if bind_ip_available(ip)}
        ready |= now_ready
        pending -= now_ready
    return ready
