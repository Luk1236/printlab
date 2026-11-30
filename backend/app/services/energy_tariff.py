"""Dynamische Stromtarif- & PV-Überschuss-Steuerung (Tibber / aWATTar / Home Assistant).

Ermöglicht strompreis- und solaroptimiertes Einplanen unkritischer Druckjobs sowie die
Umrechnung gemessener Smart-Plug-kWh in konkrete Stromkosten.
"""

from __future__ import annotations

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from backend.app.core.config import settings

try:
    from backend.app.services.secret_codec import decrypt_secret, encrypt_secret
except ImportError:
    encrypt_secret = None  # type: ignore[assignment]

    def decrypt_secret(stored: str) -> str:  # type: ignore[misc]
        return stored


logger = logging.getLogger(__name__)

_CONFIG_FILE: Path = settings.base_dir / "energy_tariff.json"
VALID_PROVIDERS = ("manual", "awattar_de", "tibber", "ha_solar")
WINDOW_CACHE_TTL_SECONDS = 30.0
_WINDOW_CACHE: dict[str, Any] = {"expires_at": 0.0, "result": None}


def clear_cache() -> None:
    """Leert den 30s-Zwischenspeicher für das Stromtarif-/PV-Zeitfenster."""
    _WINDOW_CACHE["expires_at"] = 0.0
    _WINDOW_CACHE["result"] = None


_config: dict[str, Any] = {
    "enabled": False,
    "provider": "manual",
    "max_price_ct_kwh": 28.0,
    "manual_price_ct_kwh": 30.0,
    "min_solar_surplus_w": 300.0,
    "ha_solar_entity": "",
    "api_token": os.environ.get("PRINTLAB_TIBBER_TOKEN", ""),
    "fallback_allow_print": True,
}

_PERSIST_KEYS = (
    "enabled",
    "provider",
    "max_price_ct_kwh",
    "manual_price_ct_kwh",
    "min_solar_surplus_w",
    "ha_solar_entity",
    "api_token",
    "fallback_allow_print",
)


def _load_persisted_config() -> dict[str, Any]:
    try:
        raw = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        logger.warning("Energietarif-Konfiguration %s nicht lesbar: %s", _CONFIG_FILE.name, exc)
        return {}
    if not isinstance(raw, dict):
        return {}
    restored: dict[str, Any] = {}
    for k in _PERSIST_KEYS:
        if k not in raw:
            continue
        if k == "api_token" and raw[k]:
            try:
                restored[k] = decrypt_secret(str(raw[k])) if str(raw[k]).startswith("enc:") else str(raw[k])
            except ValueError:
                restored[k] = ""
        else:
            restored[k] = raw[k]
    return restored


def _persist_config(cfg: dict[str, Any]) -> bool:
    payload: dict[str, Any] = {}
    for k in _PERSIST_KEYS:
        val = cfg.get(k)
        if k == "api_token" and val:
            payload[k] = encrypt_secret(str(val)) if encrypt_secret is not None else str(val)
        else:
            payload[k] = val
    try:
        _CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = _CONFIG_FILE.with_name(_CONFIG_FILE.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(_CONFIG_FILE)
        return True
    except OSError as exc:
        logger.error("Energietarif-Konfiguration konnte nicht gespeichert werden: %s", exc)
        return False


def get_tariff_config() -> dict[str, Any]:
    """Liefert die Tarif-/Solar-Einstellungen mit maskiertem API-Token."""
    out = dict(_config)
    tok = str(out.get("api_token") or "")
    out["api_token_set"] = bool(tok)
    out["api_token"] = "***" if tok else ""
    return out


def update_tariff_config(updates: dict[str, Any]) -> dict[str, Any]:
    """Aktualisiert Tarif-/Solar-Einstellungen und persistiert verschlüsselt."""
    if "provider" in updates and updates["provider"] not in VALID_PROVIDERS:
        raise ValueError(f"Unbekannter Energieanbieter: {updates['provider']}")
    for k in _PERSIST_KEYS:
        if k not in updates or updates[k] is None:
            continue
        if k == "api_token" and str(updates[k]).strip() == "***":
            continue
        if k in ("enabled", "fallback_allow_print"):
            _config[k] = bool(updates[k])
        elif k in ("max_price_ct_kwh", "manual_price_ct_kwh", "min_solar_surplus_w"):
            _config[k] = float(updates[k])
        else:
            _config[k] = str(updates[k]).strip()
    clear_cache()
    _persist_config(_config)
    return get_tariff_config()


async def _fetch_awattar_de(transport: httpx.AsyncBaseTransport | None = None) -> tuple[float | None, str | None]:
    now_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    max_ct = float(_config["max_price_ct_kwh"])
    async with httpx.AsyncClient(timeout=6.0, follow_redirects=False, transport=transport) as client:
        resp = await client.get("https://api.awattar.de/v1/marketdata")
        resp.raise_for_status()
        entries = (resp.json() or {}).get("data") or []

    current_ct: float | None = None
    next_cheap_at: str | None = None
    for row in entries:
        start_ms = int(row.get("start_timestamp", 0))
        end_ms = int(row.get("end_timestamp", 0))
        # aWATTar liefert EUR/MWh -> / 10 ergibt ct/kWh
        ct = round(float(row.get("marketprice", 0.0)) / 10.0, 2)
        if start_ms <= now_ms < end_ms and current_ct is None:
            current_ct = ct
        if end_ms > now_ms and ct <= max_ct and next_cheap_at is None:
            next_cheap_at = datetime.fromtimestamp(start_ms / 1000.0, tz=timezone.utc).isoformat()
    return current_ct, next_cheap_at


async def _fetch_tibber(
    token: str,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[float | None, str | None]:
    if not token:
        return None, None
    query = "{ viewer { homes { currentSubscription { priceInfo { current { total startsAt } } } } } }"
    async with httpx.AsyncClient(timeout=6.0, follow_redirects=False, transport=transport) as client:
        resp = await client.post(
            "https://api.tibber.com/v1-beta/gql",
            json={"query": query},
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        homes = (resp.json().get("data") or {}).get("viewer", {}).get("homes") or []
    if not homes:
        return None, None
    cur = ((homes[0].get("currentSubscription") or {}).get("priceInfo") or {}).get("current") or {}
    total_eur = cur.get("total")
    if total_eur is None:
        return None, None
    return round(float(total_eur) * 100.0, 2), cur.get("startsAt")


async def _read_ha_solar_watts(db: Any, entity_id: str) -> float | None:
    """Liest den aktuellen PV-Überschuss (Watt) über eine konfigurierte Home-Assistant-Entität."""
    clean_entity = entity_id.strip()
    if not clean_entity or db is None:
        return None
    try:
        from sqlalchemy import select

        from backend.app.models.settings import Settings
        from backend.app.services.homeassistant import HomeAssistantService

        rows_res = await db.execute(select(Settings).where(Settings.key.in_(["ha_url", "ha_token"])))
        rows = {r.key: r.value for r in rows_res.scalars().all()}
        ha_url = str(rows.get("ha_url") or "").strip()
        raw_tok = str(rows.get("ha_token") or "").strip()
        ha_token = decrypt_secret(raw_tok) if raw_tok.startswith("enc:") else raw_tok
        if not ha_url or not ha_token:
            return None
        svc = HomeAssistantService(ha_url, ha_token)
        states = await svc.fetch_states([clean_entity])
        entry = states.get(clean_entity) or {}
        val = entry.get("state")
        return float(val) if val not in (None, "", "unknown", "unavailable") else None
    except Exception as exc:  # noqa: BLE001 — HA-Ausfall fällt sauber auf Fallback zurück
        logger.debug("HA Solar-Entität %s nicht lesbar: %s", clean_entity, exc)
        return None


async def evaluate_dispatch_window(
    *,
    current_price_ct: float | None = None,
    solar_surplus_w: float | None = None,
    db: Any | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Bewertet, ob ein strompreis- oder PV-optimierter Druckstart jetzt sinnvoll ist."""
    use_cache = current_price_ct is None and solar_surplus_w is None and transport is None
    if (
        use_cache
        and _WINDOW_CACHE.get("result") is not None
        and time.monotonic() < float(_WINDOW_CACHE.get("expires_at", 0.0))
    ):
        return dict(_WINDOW_CACHE["result"])

    enabled = bool(_config.get("enabled"))
    provider = str(_config.get("provider") or "manual")
    max_ct = float(_config.get("max_price_ct_kwh", 28.0))
    min_solar = float(_config.get("min_solar_surplus_w", 300.0))
    next_cheap_at: str | None = None

    if not enabled:
        return {
            "enabled": False,
            "provider": provider,
            "allow_start": True,
            "reason": "Energietarif-Steuerung ist deaktiviert.",
            "current_price_ct_kwh": current_price_ct,
            "max_price_ct_kwh": max_ct,
            "solar_surplus_w": solar_surplus_w,
            "min_solar_surplus_w": min_solar,
            "next_cheap_at": None,
        }

    eff_price = current_price_ct
    if provider == "manual" and eff_price is None:
        eff_price = float(_config.get("manual_price_ct_kwh", 30.0))
    elif provider == "awattar_de" and eff_price is None:
        try:
            eff_price, next_cheap_at = await _fetch_awattar_de(transport=transport)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("aWATTar-Abruf fehlgeschlagen: %s", exc)
    elif provider == "tibber" and eff_price is None:
        try:
            eff_price, next_cheap_at = await _fetch_tibber(str(_config.get("api_token") or ""), transport=transport)
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Tibber-Abruf fehlgeschlagen: %s", exc)

    if provider == "ha_solar" and solar_surplus_w is None and db is not None:
        solar_surplus_w = await _read_ha_solar_watts(db, str(_config.get("ha_solar_entity") or ""))

    if provider == "ha_solar":
        if solar_surplus_w is None:
            allow = bool(_config.get("fallback_allow_print", True))
            reason = "Kein Solar-Messwert — Fallback greift."
        else:
            allow = float(solar_surplus_w) >= min_solar
            reason = (
                f"PV-Überschuss {solar_surplus_w:.0f} W >= {min_solar:.0f} W (Freigabe)."
                if allow
                else f"PV-Überschuss {solar_surplus_w:.0f} W unter Schwelle {min_solar:.0f} W (warte)."
            )
    else:
        if eff_price is None:
            allow = bool(_config.get("fallback_allow_print", True))
            reason = "Kein aktueller Strompreis verfügbar — Fallback greift."
        else:
            allow = float(eff_price) <= max_ct
            reason = (
                f"Strompreis {eff_price:.2f} ct/kWh <= {max_ct:.2f} ct/kWh (günstig)."
                if allow
                else f"Strompreis {eff_price:.2f} ct/kWh über Limit {max_ct:.2f} ct/kWh (warte)."
            )

    result = {
        "enabled": True,
        "provider": provider,
        "allow_start": allow,
        "reason": reason,
        "current_price_ct_kwh": eff_price,
        "max_price_ct_kwh": max_ct,
        "solar_surplus_w": solar_surplus_w,
        "min_solar_surplus_w": min_solar,
        "next_cheap_at": next_cheap_at,
    }
    if use_cache:
        _WINDOW_CACHE["result"] = dict(result)
        _WINDOW_CACHE["expires_at"] = time.monotonic() + WINDOW_CACHE_TTL_SECONDS
    return result


def estimate_job_energy_cost(kwh: float, price_ct_kwh: float | None = None) -> dict[str, float]:
    """Berechnet die echten Energiekosten in EUR anhand gemessener oder konfigurierter kWh-Preise."""
    used_kwh = max(0.0, float(kwh))
    eff_ct = float(price_ct_kwh) if price_ct_kwh is not None else float(_config.get("manual_price_ct_kwh", 30.0))
    cost_eur = round((used_kwh * eff_ct) / 100.0, 4)
    return {
        "energy_kwh": round(used_kwh, 4),
        "price_ct_kwh": round(eff_ct, 2),
        "cost_eur": cost_eur,
    }


try:
    _config.update(_load_persisted_config())
except Exception as exc:  # noqa: BLE001 — Startkonfiguration darf Import nie blockieren
    logger.warning("Energietarif Startkonfiguration übersprungen: %s", exc)
