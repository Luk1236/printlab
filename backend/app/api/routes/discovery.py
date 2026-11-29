"""
Printer discovery API endpoints.

Provides endpoints for discovering Bambu Lab printers on the local network.
Supports both SSDP discovery (for native installs) and subnet scanning (for Docker).
"""

import ipaddress
import logging

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from backend.app.core.auth import RequirePermissionIfAuthEnabled
from backend.app.core.permissions import Permission
from backend.app.core.tasks import spawn_background_task
from backend.app.models.user import User
from backend.app.services.discovery import (
    discovery_service,
    is_running_in_docker,
    subnet_scanner,
)
from backend.app.services.network_utils import get_network_interfaces

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/discovery", tags=["discovery"])

# T8g-20: Der ``start``-Endpunkt koppelt Dienste an die angefragte Dauer —
# ohne Deckel hielt ``1e9`` die SSDP-Sockets dauerhaft offen (ein Tippfehler
# im Feld wäre ein Dauerzustand). 60 s Obergrenze.
_MAX_DISCOVERY_DURATION = 60.0


class DiscoveryStatus(BaseModel):
    """Discovery status response."""

    running: bool


class DiscoveryInfo(BaseModel):
    """Discovery environment info."""

    is_docker: bool
    ssdp_running: bool
    scan_running: bool
    subnets: list[str] = []


class SubnetScanRequest(BaseModel):
    """Request to scan a subnet."""

    subnet: str  # CIDR notation, e.g., "192.168.1.0/24"
    timeout: float = 1.0  # Connection timeout per host


class SubnetScanStatus(BaseModel):
    """Subnet scan status response."""

    running: bool
    scanned: int
    total: int


class DiscoveredPrinterResponse(BaseModel):
    """Discovered printer response."""

    serial: str
    name: str
    ip_address: str
    model: str | None = None
    discovered_at: str | None = None


@router.get("/info", response_model=DiscoveryInfo)
async def get_discovery_info(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Get discovery environment info (Docker detection, etc.)."""
    subnets = [iface["subnet"] for iface in get_network_interfaces()]
    return DiscoveryInfo(
        is_docker=is_running_in_docker(),
        ssdp_running=discovery_service.is_running,
        scan_running=subnet_scanner.is_running,
        subnets=subnets,
    )


@router.get("/status", response_model=DiscoveryStatus)
async def get_discovery_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Get the current SSDP discovery status."""
    return DiscoveryStatus(running=discovery_service.is_running)


@router.post("/start", response_model=DiscoveryStatus)
async def start_discovery(
    duration: float = Query(10.0, ge=1.0, le=_MAX_DISCOVERY_DURATION, description="Sekunden, gedeckt bei 60 (T8g-20)"),
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Start SSDP printer discovery.

    Args:
        duration: Discovery duration in seconds (1–60, T8g-20-Deckel)
    """
    await discovery_service.start(duration=duration)
    return DiscoveryStatus(running=discovery_service.is_running)


@router.post("/stop", response_model=DiscoveryStatus)
async def stop_discovery(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Stop SSDP printer discovery."""
    await discovery_service.stop()
    return DiscoveryStatus(running=discovery_service.is_running)


@router.get("/printers", response_model=list[DiscoveredPrinterResponse])
async def get_discovered_printers(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Get list of discovered printers (from both SSDP and subnet scan)."""
    # Combine results from both discovery methods
    printers = {}

    # Add SSDP discovered printers
    for p in discovery_service.discovered_printers:
        printers[p.ip_address] = p

    # Add subnet scan discovered printers — sie ergänzen nur: eine IP, die
    # SSDP schon gefunden hat, wird nicht verdrängt (der Kommentartext
    # behauptete früher das Gegenteil des Codes, T8g-20).
    for p in subnet_scanner.discovered_printers:
        if p.ip_address not in printers:
            printers[p.ip_address] = p

    return [
        DiscoveredPrinterResponse(
            serial=p.serial,
            name=p.name,
            ip_address=p.ip_address,
            model=p.model,
            discovered_at=p.discovered_at,
        )
        for p in printers.values()
    ]


# Subnet scanning endpoints (for Docker environments)


def _ensure_local_subnet(subnet: str) -> None:
    """T8g-20: nur das lokal angeschlossene Netz scannen.

    Eine Freigabe beliebiger CIDRs für ``DISCOVERY_SCAN``-Träger machte den
    Endpunkt zum Port-Scanner für geroutete RFC-1918- oder Public-Netze. Der
    Scan muss daher Subnetz eines tatsächlich vorhandenen Interface-Netzes
    sein — Muster des URL-Safety-Guards: den Zielort zuerst deuten, erst
    danach zulassen.
    """
    try:
        requested = ipaddress.ip_network(subnet.strip(), strict=False)
    except ValueError as exc:
        # 422 statt 400: der Feldwert ist strukturell unbrauchbar
        # (FastAPI-Validierungskonvention).
        raise HTTPException(422, f"Ungültige Subnetz-Angabe: {subnet!r} ({exc})") from exc
    for iface in get_network_interfaces():
        raw = iface.get("subnet")
        if not raw:
            continue
        try:
            local_net = ipaddress.ip_network(str(raw), strict=False)
            if requested.subnet_of(local_net):
                return
        except (TypeError, ValueError):
            continue  # IPv4/IPv6-Mismatch oder unbrauchbare Interface-Netze
    raise HTTPException(
        403,
        "Subnet-Scan nur im lokal angeschlossenen Netz — gültige Netze stehen in GET /discovery/info.",
    )


@router.post("/scan", response_model=SubnetScanStatus)
async def start_subnet_scan(
    request: SubnetScanRequest,
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Start a subnet scan for Bambu printers.

    Use this when running in Docker where SSDP multicast doesn't work.

    Args:
        request: Subnet to scan in CIDR notation (nur lokal angeschlossene
        Netze, T8g-20).
    """
    _ensure_local_subnet(request.subnet)

    # Start scan in background
    spawn_background_task(
        subnet_scanner.scan_subnet(request.subnet, request.timeout),
        name=f"subnet-scan-{request.subnet}",
    )

    # Return immediate status
    scanned, total = subnet_scanner.progress
    return SubnetScanStatus(
        running=subnet_scanner.is_running,
        scanned=scanned,
        total=total,
    )


@router.get("/scan/status", response_model=SubnetScanStatus)
async def get_scan_status(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Get the current subnet scan status."""
    scanned, total = subnet_scanner.progress
    return SubnetScanStatus(
        running=subnet_scanner.is_running,
        scanned=scanned,
        total=total,
    )


@router.post("/scan/stop", response_model=SubnetScanStatus)
async def stop_subnet_scan(
    _: User | None = RequirePermissionIfAuthEnabled(Permission.DISCOVERY_SCAN),
):
    """Stop the current subnet scan."""
    subnet_scanner.stop()
    scanned, total = subnet_scanner.progress
    return SubnetScanStatus(
        running=subnet_scanner.is_running,
        scanned=scanned,
        total=total,
    )
