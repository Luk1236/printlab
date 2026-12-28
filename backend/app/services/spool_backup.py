"""Ersatzrolle je AMS-Fach: welches Fach übernimmt, wenn die Rolle während des Drucks leer wird.

Den Wechsel macht immer der Drucker selbst, ohne Pause. PrintLab richtet ihn nur ein, auf einem von zwei Wegen:

* ``printer`` - Die Firmware kennt frei wählbare Ersatzrollen (``ams_refill``). Farbe und Marke dürfen abweichen.
* ``matched`` - Ältere Firmware wechselt nur zwischen Fächern mit gleichem Profil und gleicher Farbe. PrintLab trägt
  dann beim Ersatzfach die Angaben des ersten Fachs ein und merkt sich die alten. Rollen mit Bambu-Chip gehen so nicht,
  ihre Angaben gibt der Chip vor.

Das Material muss in beiden Fällen dasselbe sein. Gemerkt wird nur der zweite Weg, in ``data/spool_backup.json``; den
ersten verwaltet der Drucker.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from dataclasses import replace
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import settings
from backend.app.models.spool_assignment import SpoolAssignment
from backend.app.services import ams_refill, kprofile_drift
from backend.app.services.ams_refill import Slot
from backend.app.services.printer_manager import printer_manager
from backend.app.utils.filament_ids import filament_id_to_setting_id
from backend.app.utils.filament_types import printer_filament_type
from backend.app.utils.printer_models import is_dual_nozzle_model
from backend.app.utils.tray_split import global_tray_id

logger = logging.getLogger(__name__)

CONFIG_PATH = settings.base_dir / "spool_backup.json"
CONFIRM_SECONDS = 6.0
_POLL_SECONDS = 0.25
_ACTIVE_STATES = frozenset({"PREPARE", "SLICING", "RUNNING", "PAUSE"})
_COPIED = ("tray_info_idx", "tray_type", "tray_sub_brands", "tray_color", "nozzle_temp_min", "nozzle_temp_max")


class SpoolBackupError(Exception):
    """``code`` ist der Schlüssel, unter dem die Oberfläche den Grund in ihrer Sprache nennt."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class _Store:
    def __init__(self, path=CONFIG_PATH):
        self.path = path
        self._lock = threading.RLock()
        self._data: dict[str, list[dict[str, Any]]] | None = None

    def _load(self) -> dict[str, list[dict[str, Any]]]:
        if self._data is None:
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            self._data = data if isinstance(data, dict) else {}
        return self._data

    def links(self, printer_id: int) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._load().get(str(printer_id), []))

    def replace(self, printer_id: int, links: list[dict[str, Any]]) -> None:
        with self._lock:
            data = {**self._load(), str(printer_id): links}
            # Erst speichern, dann übernehmen: ohne die alten Fachdaten ließe sich nichts zurückstellen.
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)
            self._data = data


store = _Store()
_locks: dict[int, asyncio.Lock] = {}


def _trays(state: Any) -> dict[Slot, dict[str, Any]]:
    trays: dict[Slot, dict[str, Any]] = {}
    for unit in (getattr(state, "raw_data", None) or {}).get("ams") or []:
        if not isinstance(unit, dict):
            continue
        for index, tray in enumerate(unit.get("tray") or []):
            if isinstance(tray, dict):
                trays.setdefault((int(unit.get("id", 0)), int(tray.get("id", index))), tray)
    return trays


def _has_chip(tray: dict[str, Any]) -> bool:
    return any(str(tray.get(key) or "").strip("0") for key in ("tray_uuid", "tag_uid"))


def _color(tray: dict[str, Any]) -> str:
    return str(tray.get("tray_color") or "").strip().lstrip("#").upper()


def _same_filament(a: dict[str, Any], b: dict[str, Any]) -> bool:
    preset = a.get("tray_info_idx") or ""
    return bool(preset) and preset == (b.get("tray_info_idx") or "") and _color(a)[:6] == _color(b)[:6]


def _slot(ref: dict[str, Any]) -> Slot:
    return int(ref["ams_id"]), int(ref["tray_id"])


def _ref(slot: Slot) -> dict[str, int]:
    return {"ams_id": slot[0], "tray_id": slot[1]}


def _find(printer_id: int, slot: Slot) -> dict[str, Any] | None:
    return next((link for link in store.links(printer_id) if _slot(link["backup"]) == slot), None)


def links(printer_id: int) -> list[dict[str, Any]]:
    """Alle festgelegten Ersatzrollen. ``active`` heißt: Nach dem, was der Drucker meldet, wird gewechselt."""
    state = printer_manager.get_status(printer_id)
    trays = _trays(state)
    result = [
        {"primary": _ref(primary), "backup": _ref(backup), "kind": "printer", "active": primary in trays}
        for primary, backup in ams_refill.manual_links(state)
    ]
    for link in store.links(printer_id):
        primary, backup = _slot(link["primary"]), _slot(link["backup"])
        applied = link["applied"]
        same = all(slot in trays and _same_filament(trays[slot], applied) for slot in (primary, backup))
        active = same and ams_refill.confirmed(state, primary, backup) is not False
        original = link["original"]
        result.append(
            {
                "primary": _ref(primary),
                "backup": _ref(backup),
                "kind": "matched",
                "active": active,
                "original": {
                    "name": original.get("tray_sub_brands") or original.get("tray_type"),
                    "color": _color(original) or None,
                },
            }
        )
    backup_on = getattr(state, "ams_filament_backup", None) is not False
    return [{**link, "active": link["active"] and backup_on} for link in result]


def overview(printer_id: int) -> dict[str, Any]:
    state = printer_manager.get_status(printer_id)
    return {
        "free_choice": bool(getattr(state, "refill_manual", False)),
        "links": links(printer_id),
        "slots": [
            {
                **_ref(slot),
                "preset": tray.get("tray_info_idx") or None,
                "material": printer_filament_type(tray.get("tray_type") or ""),
                "name": tray.get("tray_sub_brands") or tray.get("tray_type"),
                "color": _color(tray) or None,
                "has_chip": _has_chip(tray),
            }
            for slot, tray in sorted(_trays(state).items())
            if tray.get("tray_type")
        ],
    }


def backup_trays(printer_id: int) -> dict[int, int]:
    """``{Fachnummer der Ersatzrolle: Fachnummer, für die sie einspringt}``.

    Auch nicht mehr aktive Paare zählen: Ein leeres Fach meldet kein Filament mehr, der Wechsel ist trotzdem passiert.
    """
    state = printer_manager.get_status(printer_id)
    pairs = ams_refill.manual_links(state)
    pairs += [(_slot(link["primary"]), _slot(link["backup"])) for link in store.links(printer_id)]
    return {global_tray_id(*backup): global_tray_id(*primary) for primary, backup in pairs}


def linked_slots(printer_id: int | None) -> list[tuple[Slot, Slot]]:
    """Paare, deren Restfilament zusammenzählt."""
    if printer_id is None:
        return []
    return [(_slot(link["primary"]), _slot(link["backup"])) for link in links(printer_id) if link["active"]]


def pool_linked_slots(printer_id: int | None, materials: list) -> list:
    """Gibt der Ersatzrolle denselben Vorratsschlüssel wie der ersten, damit ihr Rest beim Druckstart mitzählt."""
    pairs = linked_slots(printer_id)
    if not pairs:
        return materials
    keys = {(m.ams_id, m.tray_id): m.material_key for m in materials}
    for primary, backup in pairs:
        if primary in keys and backup in keys:
            old, new = keys[backup], keys[primary]
            keys = {slot: new if key == old else key for slot, key in keys.items()}
    return [replace(m, material_key=keys[(m.ams_id, m.tray_id)]) for m in materials]


async def _wait_for(check) -> bool:
    deadline = asyncio.get_running_loop().time() + CONFIRM_SECONDS
    while not check():
        if asyncio.get_running_loop().time() >= deadline:
            return False
        await asyncio.sleep(_POLL_SECONDS)
    return True


async def _await_reply(client: Any, sequence_id: str | None) -> None:
    if sequence_id is None:
        raise SpoolBackupError("offline")
    replies = client.state.refill_replies
    if not await _wait_for(lambda: sequence_id in replies):
        raise SpoolBackupError("no_answer")
    result = replies.pop(sequence_id)
    if result not in (0, 1):
        raise SpoolBackupError(ams_refill.RESULT_CODES.get(result, "rejected"))


async def _set_fingerprint(db: AsyncSession, printer_id: int, slot: Slot, tray: dict[str, Any]) -> None:
    """Die zugewiesene Lagerrolle bleibt dieselbe, auch wenn das Fach andere Angaben bekommt. Ohne das würde PrintLab
    die Zuweisung bei der nächsten Meldung als „andere Rolle“ lösen."""
    row = await db.scalar(
        select(SpoolAssignment).where(
            SpoolAssignment.printer_id == printer_id,
            SpoolAssignment.ams_id == slot[0],
            SpoolAssignment.tray_id == slot[1],
        )
    )
    if row is not None:
        row.fingerprint_color = tray.get("tray_color") or ""
        row.fingerprint_type = tray.get("tray_type") or ""
        await db.commit()


async def _write_slot(client: Any, slot: Slot, values: dict[str, Any]) -> bool:
    sent = client.ams_set_filament_setting(
        ams_id=slot[0],
        tray_id=slot[1],
        tray_info_idx=values.get("tray_info_idx") or "",
        tray_type=values.get("tray_type") or "",
        tray_sub_brands=values.get("tray_sub_brands") or "",
        tray_color=_color(values) or "00000000",
        nozzle_temp_min=int(values.get("nozzle_temp_min") or 0),
        nozzle_temp_max=int(values.get("nozzle_temp_max") or 0),
        setting_id=filament_id_to_setting_id(values.get("tray_info_idx") or ""),
    )
    if not sent:
        raise SpoolBackupError("offline")
    return await _wait_for(lambda: _same_filament(_trays(client.state).get(slot, {}), values))


def _select_k_profile(client: Any, printer_id: int, slot: Slot, extruder: int, values: dict[str, Any]) -> None:
    """Die Kalibrierung hängt am Filamentprofil, deshalb gilt nach dem Angleichen die der ersten Rolle."""
    cali_idx = values.get("cali_idx")
    if not isinstance(cali_idx, int) or cali_idx < 0:
        return
    nozzles = client.state.nozzles
    diameter = nozzles[extruder].nozzle_diameter if extruder < len(nozzles) else ""
    client.extrusion_cali_sel(
        ams_id=slot[0],
        tray_id=slot[1],
        cali_idx=cali_idx,
        filament_id=values["tray_info_idx"],
        nozzle_diameter=diameter or "0.4",
    )
    kprofile_drift.note_slot_configured(printer_id, slot[0], slot[1], cali_idx)


def _connected_client(printer_id: int) -> Any:
    client = printer_manager.get_client(printer_id)
    if client is None or not client.state.connected:
        raise SpoolBackupError("offline")
    return client


def _in_use(state: Any, slot: Slot) -> bool:
    loaded = slot[0] if slot[0] >= 128 else slot[0] * 4 + slot[1]
    return state.state in _ACTIVE_STATES and state.tray_now == loaded


def _extruder(printer_id: int, state: Any, slot: Slot) -> int:
    if not is_dual_nozzle_model(printer_manager.get_model(printer_id) or ""):
        return 0
    return int((state.ams_extruder_map or {}).get(str(slot[0]), 0))


async def assign(db: AsyncSession, printer_id: int, primary: Slot, backup: Slot) -> None:
    """Legt ``backup`` als Ersatz für ``primary`` fest und schaltet den automatischen Wechsel ein."""
    async with _locks.setdefault(printer_id, asyncio.Lock()):
        client = _connected_client(printer_id)
        state = client.state
        trays = _trays(state)
        if primary == backup:
            raise SpoolBackupError("same_slot")
        first, second = trays.get(primary), trays.get(backup)
        if not first or not second or not first.get("tray_type") or not second.get("tray_type"):
            raise SpoolBackupError("slot_empty")
        if printer_filament_type(first["tray_type"]) != printer_filament_type(second["tray_type"]):
            raise SpoolBackupError("material")
        extruder = _extruder(printer_id, state, primary)
        if extruder != _extruder(printer_id, state, backup):
            raise SpoolBackupError("extruder")
        if (primary, backup) in ams_refill.manual_links(state) or _find(printer_id, backup):
            raise SpoolBackupError("already_linked")

        if state.ams_filament_backup is not True and not client.set_ams_filament_backup(True):
            raise SpoolBackupError("offline")

        if state.refill_manual:
            await _await_reply(client, ams_refill.send_link(client, primary, backup))
        elif not _same_filament(first, second):
            await _match(db, client, printer_id, primary, backup, extruder)
        logger.info("[Ersatzrolle] Drucker %s: %s übernimmt für %s", printer_id, backup, primary)


async def _match(db: AsyncSession, client: Any, printer_id: int, primary: Slot, backup: Slot, extruder: int) -> None:
    trays = _trays(client.state)
    first, second = dict(trays[primary]), dict(trays[backup])
    if not first.get("tray_info_idx"):
        raise SpoolBackupError("no_profile")
    if _has_chip(second):
        raise SpoolBackupError("chip")
    if _in_use(client.state, backup):
        raise SpoolBackupError("in_use")
    before = store.links(printer_id)
    link = {
        "primary": _ref(primary),
        "backup": _ref(backup),
        "original": {key: second.get(key) for key in _COPIED},
        "applied": {key: first.get(key) for key in _COPIED},
    }
    store.replace(printer_id, [*before, link])
    try:
        await _set_fingerprint(db, printer_id, backup, first)
        if not await _write_slot(client, backup, first):
            raise SpoolBackupError("no_answer")
    except Exception:
        store.replace(printer_id, before)
        await _set_fingerprint(db, printer_id, backup, second)
        raise
    _select_k_profile(client, printer_id, backup, extruder, first)


async def remove(db: AsyncSession, printer_id: int, backup: Slot) -> None:
    """Hebt die Ersatzrolle auf. Ein angeglichenes Fach bekommt seine alten Angaben zurück."""
    async with _locks.setdefault(printer_id, asyncio.Lock()):
        client = _connected_client(printer_id)
        link = _find(printer_id, backup)
        if link is None:
            if backup not in {slot for _, slot in ams_refill.manual_links(client.state)}:
                raise SpoolBackupError("not_linked")
            await _await_reply(client, ams_refill.send_unlink(client, backup))
            return
        tray = _trays(client.state).get(backup) or {}
        # Nur zurückstellen, was PrintLab selbst eingetragen hat. Liegt dort inzwischen etwas anderes, bleibt es so.
        if _same_filament(tray, link["applied"]) and not _has_chip(tray):
            if _in_use(client.state, backup):
                raise SpoolBackupError("in_use")
            await _set_fingerprint(db, printer_id, backup, link["original"])
            try:
                restored = await _write_slot(client, backup, link["original"])
            except SpoolBackupError:
                restored = False
            if not restored and link["original"].get("tray_info_idx"):
                await _set_fingerprint(db, printer_id, backup, link["applied"])
                raise SpoolBackupError("no_answer")
        store.replace(printer_id, [entry for entry in store.links(printer_id) if _slot(entry["backup"]) != backup])
