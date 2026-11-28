"""Schreib-Helfer fuer die Spool-Inventar-Routen.

Klein, bewusst ohne Route-Importe (T7c-09-Schichtbruch bleibt dokumentiert):
Diese Funktionen sammeln die Praeflight- und Sync-Logik, die sonst in
``api/routes/inventory.py`` die Dateigroesse weiter anheben wuerde —

- die je-Drucker-Zuweisungs-Sperre aus der MQTT-Schicht (#T7c-01),
- Zuweisungs-Referenzpruefung fuer Spool-Loeschungen (T7c-12),
- den AMS-Gewichtssync ``/sync-ams-weights`` inklusive des
  "ueberschreibt praezises Tracking nicht ohne Kraft"-Guards (T7b-15) und
- den FilamentColors.xyz-Farbsync (T7c-07: Hex-Validierung, Seitenlimit,
  ein Select je Seite statt N+1 je Swatch).
"""

import logging
import re
from collections.abc import AsyncIterator

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.app.models.color_catalog import ColorCatalogEntry
from backend.app.models.spool_assignment import SpoolAssignment

logger = logging.getLogger(__name__)

# Obergrenze fuer die synchronisierten Spulen je Lauf — ein Recovery-Tool
# gegen die eigene Zuweisungstabelle, nicht fuer Bestaende in Millionengroesse.
_MAX_SYNC_ASSIGNMENTS = 1000

# FilamentColors.xyz API und Grenzen des Farbsyncs (T7c-07).
FILAMENT_COLORS_API = "https://filamentcolors.xyz/api"
MAX_COLOR_SYNC_PAGES = 25
# Gleiche Grammatik wie die CRUD-Schemata (_HEX_COLOR_PATTERN): nur gültige
# hex-Werte landen in der Tabelle, sonst überspringt `/colors/map` die Zeile
# still.
_HEX_COLOR_PATTERN = re.compile(r"^#?[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")


def ams_assignment_lock(printer_id: int):
    """The per-printer assignment lock shared with the MQTT paths (#T7c-01).

    Lives in ``services.mqtt_status_flow`` (re-exported through ``main``) so
    the REST assign/unassign paths serialise against the same registry the
    RFID/unlink passes use. Imported at call time to keep the route module
    free of the main-facade import chain.
    """
    from backend.app.services.mqtt_status_flow import _get_ams_assignment_lock

    return _get_ams_assignment_lock(printer_id)


async def list_assignments_for_spools(db: AsyncSession, spool_ids: list[int]) -> list[SpoolAssignment]:
    """Active slot assignments hanging off the given spools, printer pre-loaded."""
    result = await db.execute(
        select(SpoolAssignment)
        .options(selectinload(SpoolAssignment.printer))
        .where(SpoolAssignment.spool_id.in_(spool_ids))
    )
    return list(result.scalars().all())


def describe_assignment_blocks(assignments: list[SpoolAssignment]) -> str:
    """Human-readable (printer, slot) list for a 409 on a spool delete."""
    return "; ".join(
        f"Printer {assignment.printer_id} AMS{assignment.ams_id}-T{assignment.tray_id}"
        for assignment in assignments
    )


async def sync_weights_from_ams(
    db: AsyncSession,
    printer_manager,
    find_tray_in_ams_data,
    apply: bool,
) -> dict:
    """AMS-Gewichtssync: melden oder (mit ``apply``) schreiben — T7b-15.

    Standardmaessig nur Melden: die Route sagt, was sie aendern wuerde, und
    schreibt nichts. Erst mit ``apply=true`` geht sie in die Schreibweise.
    Auch dann ueberschreibt sie kein ``weight_used``, fuer das bereits ein
    praezises Tracking-Ergebnis vorliegt (SpoolUsageHistory-Zeilen — der
    Druckabschluss bucht die Gramm per 3MF/G-Code) oder das Spool gewicht-
    gesperrt ist bzw. keinen Drucker-/Traybefund liefert.

    Returns:
        dict mit ``apply``-Flag, ``synced``/``would_sync``, ``skipped`` und
        der Zahl der vom praezisen Tracking geschuetzten Spulen.
    """
    from backend.app.models.spool_usage_history import SpoolUsageHistory

    result = await db.execute(
        select(SpoolAssignment)
        .options(selectinload(SpoolAssignment.spool))
        .limit(_MAX_SYNC_ASSIGNMENTS)
    )
    assignments = list(result.scalars().all())
    logger.info("AMS weight sync: found %d assignments", len(assignments))

    # Praezises Tracking = es existiert mindestens eine Verbrauchszeile aus
    # dem Druckabschluss fuer die Spule. Die AMS-Prozente sind zu grob, um das
    # zu ersetzen; ein Spool mit Buchungen wird nicht ueberschrieben.
    result = await db.execute(select(SpoolUsageHistory.spool_id).distinct())
    precisely_tracked = {row[0] for row in result.all()}

    synced = 0
    skipped = 0
    blocked_precise: list[int] = []

    for assignment in assignments:
        spool = assignment.spool
        if not spool:
            logger.debug("AMS weight sync: assignment %d has no spool", assignment.id)
            skipped += 1
            continue

        if spool.weight_locked:
            logger.debug("AMS weight sync: spool %d is weight-locked, skipping", spool.id)
            skipped += 1
            continue

        if spool.id in precisely_tracked:
            # T7b-15: das praezise Tracking-Ergebnis (Gramm aus 3MF/G-Code)
            # gewinnt gegen die groben AMS-Prozente; nur melden.
            blocked_precise.append(spool.id)
            logger.info(
                "AMS weight sync: spool %d has precise usage tracking on record — not overwritten",
                spool.id,
            )
            continue

        state = printer_manager.get_status(assignment.printer_id)
        if not state or not state.raw_data:
            logger.info(
                "AMS weight sync: printer %d not connected, skipping spool %d",
                assignment.printer_id,
                spool.id,
            )
            skipped += 1
            continue

        ams_raw = state.raw_data.get("ams", [])
        if isinstance(ams_raw, dict):
            ams_raw = ams_raw.get("ams", [])
        tray = find_tray_in_ams_data(ams_raw, assignment.ams_id, assignment.tray_id)
        if not tray:
            logger.info(
                "AMS weight sync: no tray data for spool %d (printer %d AMS%d-T%d)",
                spool.id,
                assignment.printer_id,
                assignment.ams_id,
                assignment.tray_id,
            )
            skipped += 1
            continue

        remain_raw = tray.get("remain")
        if remain_raw is None:
            logger.debug("AMS weight sync: no remain value for spool %d", spool.id)
            skipped += 1
            continue

        try:
            remain_val = int(remain_raw)
        except (TypeError, ValueError):
            skipped += 1
            continue

        if remain_val < 0 or remain_val > 100:
            logger.debug("AMS weight sync: invalid remain=%s for spool %d", remain_raw, spool.id)
            skipped += 1
            continue

        lw = spool.label_weight or 1000
        new_used = round(lw * (100 - remain_val) / 100.0, 1)
        old_used = spool.weight_used or 0

        if round(old_used, 1) != new_used:
            logger.info(
                "AMS weight sync: spool %d weight_used %s -> %s (remain=%d%%)",
                spool.id,
                old_used,
                new_used,
                remain_val,
            )
            if apply:
                spool.weight_used = new_used
            synced += 1
        else:
            skipped += 1

    if apply and synced:
        await db.commit()
    return {
        "apply": apply,
        "synced": synced if apply else 0,
        "would_sync": None if apply else synced,
        "skipped": skipped,
        "blocked_precise_tracking": blocked_precise,
    }


async def iter_color_sync_events() -> AsyncIterator[dict]:
    """One async-generator for the FilamentColors.xyz color sync (#T7c-07).

    Yielded dicts are plain SSE-event payloads ("progress" / "complete" /
    "error") — the SSE-Route ist nur noch ein dünner JSON-Stempel der
    Ereignisse. Verbesserungen gegenüber dem Route-Inline-Pfad:

    - Ein Select je Seite statt einem SELECT je Swatch (N+1 bei 600+
      Swatches), Vermeidung wie in spool_csv._load_color_catalog,
    - hex_color wird gegen die CRUD-Grammatik geprüft; kaputte Swatches
      werden als skipped gezählt statt ins Katalogschema zu geraten, das
      `/colors/map` still überspringt,
    - die Seiten-Loop ist gedeckelt (MAX_COLOR_SYNC_PAGES), so dass ein
      weiterer API-Stream nicht beliebig lange eine Verbindung und
      DB-Sessions offen hält,
    - die breite except-Klasse bleibt (der SSE-Strom darf nicht kippen),
      protokolliert aber mit vollem Stack, ohne interne Details an den
      Client durchzureichen.
    """
    from backend.app.core.database import async_session

    added = 0
    skipped = 0
    total_fetched = 0
    total_available = 0

    try:
        # Identify honestly as PrintLab rather than leaking httpx's
        # default "python-httpx/x.y" UA — consistent with every other
        # outbound client (bambu_cloud, makerworld, firmware_check).
        async with httpx.AsyncClient(
            timeout=120.0,
            headers={"User-Agent": "PrintLab/1.0 (+https://github.com/Luk1236/printlab)"},
        ) as client:
            page = 1
            while True:
                response = await client.get(
                    f"{FILAMENT_COLORS_API}/swatch/",
                    params={"page": page},
                )
                response.raise_for_status()
                data = response.json()
                total_available = data.get("count", total_available)
                results = data.get("results", [])
                if not results:
                    break

                async with async_session() as db:
                    # Ein Select je Seite statt je Swatch: dieselbe
                    # N+1-Vermeidung, die der CSV-Import mit
                    # _load_color_catalog schon praktiziert (#T7c-07).
                    catalog_result = await db.execute(
                        select(
                            ColorCatalogEntry.manufacturer,
                            ColorCatalogEntry.color_name,
                            ColorCatalogEntry.material,
                        )
                    )
                    existing_keys = {(name, entry_mat, mat) for name, entry_mat, mat in catalog_result.all()}
                    for swatch in results:
                        total_fetched += 1
                        manufacturer_data = swatch.get("manufacturer")
                        manufacturer_name = (
                            manufacturer_data.get("name", "") if isinstance(manufacturer_data, dict) else ""
                        )
                        filament_type_data = swatch.get("filament_type")
                        mat = filament_type_data.get("name", "") if isinstance(filament_type_data, dict) else None
                        color_name_val = swatch.get("color_name", "")
                        hex_color_val = swatch.get("hex_color", "")

                        if not manufacturer_name or not color_name_val or not hex_color_val:
                            skipped += 1
                            continue

                        if not _HEX_COLOR_PATTERN.fullmatch(hex_color_val):
                            skipped += 1
                            continue

                        if not hex_color_val.startswith("#"):
                            hex_color_val = f"#{hex_color_val}"

                        if (manufacturer_name, color_name_val, mat) in existing_keys:
                            skipped += 1
                        else:
                            db.add(
                                ColorCatalogEntry(
                                    manufacturer=manufacturer_name,
                                    color_name=color_name_val,
                                    hex_color=hex_color_val.upper(),
                                    material=mat,
                                    is_default=False,
                                )
                            )
                            existing_keys.add((manufacturer_name, color_name_val, mat))
                            added += 1

                    await db.commit()

                yield {
                    "type": "progress",
                    "added": added,
                    "skipped": skipped,
                    "total_fetched": total_fetched,
                    "total_available": total_available,
                }

                if page >= MAX_COLOR_SYNC_PAGES or not data.get("next") or total_fetched >= total_available:
                    break
                page += 1

            if page >= MAX_COLOR_SYNC_PAGES:
                logger.warning(
                    "Color sync stopped at the %d-page limit (fetched %d swatches)",
                    MAX_COLOR_SYNC_PAGES,
                    total_fetched,
                )

        yield {
            "type": "complete",
            "added": added,
            "skipped": skipped,
            "total_fetched": total_fetched,
            "total_available": total_available,
        }

    except httpx.HTTPError as e:
        logger.error("HTTP error syncing from FilamentColors.xyz: %s", e)
        yield {"type": "error", "error": "Color source is not reachable"}
    except Exception:
        # Breiter Fang bleibt (der SSE-Strom darf nicht kippen), aber die
        # Ausnahme wird vollständig protokolliert statt nur der Message.
        logger.exception("Error syncing from FilamentColors.xyz")
        yield {"type": "error", "error": "Unexpected error during sync"}
