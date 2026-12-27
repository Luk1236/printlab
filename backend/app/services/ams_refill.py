"""Ersatzrollen, die der Drucker selbst verwaltet (``RefillInfo``).

Neuere Bambu-Firmware lässt für ein AMS-Fach eine beliebige Ersatzrolle festlegen, auch mit anderer Farbe oder Marke.
Aufbau und Befehle folgen dem offenen Quelltext von Bambu Studio (``DevFilaAutoRefillMgr``):

* ``fun2`` Bit 25: Der Drucker meldet seine Ketten als ``RefillInfo``. Bit 26: Sie lassen sich von Hand ändern.
* ``print.command = "refill"``: ``refill_command`` 3 ändert eine Kette. Ein Fach steht als ``ams_id << 8 | tray_id``.

Ob ein Drucker das kann, steht nur in ``fun2``. Fehlt das Feld, gilt es als nicht unterstützt.
"""

from __future__ import annotations

import itertools
import json
from typing import Any

Slot = tuple[int, int]

_FUN2_REFILL_INFO = 25
_FUN2_MANUAL_EDIT = 26
_COMMAND_EDIT = 3
_MAX_REPLIES = 8

# ``result`` in der Antwort des Druckers, übersetzt in die Fehlerschlüssel der Oberfläche. 0 und 1 heißen „übernommen“.
RESULT_CODES = {
    -1: "rejected",
    -2: "backup_off",
    -3: "rejected",
    -4: "slot_blocked",
    -5: "slot_empty",
    -6: "slot_blocked",
}

_sequence = itertools.count(1)


def encode_slot(slot: Slot) -> int:
    return ((slot[0] & 0xFF) << 8) | (slot[1] & 0xFF)


def decode_slot(pos: int) -> Slot:
    return (pos >> 8) & 0xFF, pos & 0xFF


def _flag(fun2: Any, bit: int) -> bool:
    return bool((int(str(fun2).strip(), 16) >> bit) & 1)


def _parse_chains(raw: Any) -> list[list[dict[str, Any]]]:
    chains = []
    for item in raw if isinstance(raw, list) else []:
        members = []
        for spool in (item.get("spool") or []) if isinstance(item, dict) else []:
            pos = spool.get("pos") if isinstance(spool, dict) else None
            if isinstance(pos, int) and pos >= 0:
                ams_id, tray_id = decode_slot(pos)
                members.append({"ams_id": ams_id, "tray_id": tray_id, "manual": spool.get("ext") == 1})
        if members:
            chains.append(members)
    return chains


def _note_confirmed_groups(state: Any, print_data: dict[str, Any]) -> None:
    """``filam_bak``: je Gruppe eine Bitmaske der Fächer, zwischen denen der Drucker wechselt."""
    device = print_data.get("device")
    extruder = device.get("extruder") if isinstance(device, dict) else None
    info = extruder.get("info") if isinstance(extruder, dict) else None
    found = [e["filam_bak"] for e in info or [] if isinstance(e, dict) and isinstance(e.get("filam_bak"), list)]
    if found:
        state.refill_groups = [mask for masks in found for mask in masks if isinstance(mask, int)]


def _mask_bit(slot: Slot) -> int:
    # AMS HT zählt ab 16, alle anderen Einheiten vier Fächer am Stück.
    return slot[0] - 128 + 16 if slot[0] >= 128 else slot[0] * 4 + slot[1]


def confirmed(state: Any, primary: Slot, backup: Slot) -> bool | None:
    """Ob der Drucker zwischen beiden Fächern wechselt. ``None``, wenn er darüber nichts meldet."""
    groups = getattr(state, "refill_groups", None)
    if groups is None:
        return None
    both = (1 << _mask_bit(primary)) | (1 << _mask_bit(backup))
    return any(mask & both == both for mask in groups)


def note_report(state: Any, print_data: dict[str, Any]) -> None:
    """Übernimmt Fähigkeiten, Ketten und Antworten aus einer Druckermeldung. Läuft bei jeder Meldung mit."""
    command = print_data.get("command")
    if command == "refill":
        replies = state.refill_replies
        replies[str(print_data.get("sequence_id"))] = print_data.get("result")
        while len(replies) > _MAX_REPLIES:
            replies.pop(next(iter(replies)))
        return
    # Antworten auf andere Befehle wiederholen unsere eigenen Felder und sagen nichts über den Drucker.
    if command not in (None, "push_status"):
        return
    if "fun2" in print_data:
        try:
            state.refill_manual = _flag(print_data["fun2"], _FUN2_REFILL_INFO) and _flag(
                print_data["fun2"], _FUN2_MANUAL_EDIT
            )
        except ValueError:
            pass
    _note_confirmed_groups(state, print_data)
    if "RefillInfo" in print_data:
        state.refill_chains = _parse_chains(print_data["RefillInfo"])


def _publish(client: Any, **fields: Any) -> str | None:
    """Schickt eine Änderung und liefert ihre Nummer, unter der die Antwort ankommt. ``None`` ohne Verbindung."""
    if not client._client or not client.state.connected:
        return None
    sequence_id = f"refill-{next(_sequence)}"
    command = {"command": "refill", "sequence_id": sequence_id, "refill_command": _COMMAND_EDIT, **fields}
    client._client.publish(client.topic_publish, json.dumps({"print": command}), qos=1)
    return sequence_id


def send_link(client: Any, primary: Slot, backup: Slot) -> str | None:
    """Hängt ``backup`` hinter ``primary``. Gibt es für ``primary`` noch keine Kette, entsteht sie dabei."""
    in_chain = any((m["ams_id"], m["tray_id"]) == primary for chain in client.state.refill_chains for m in chain)
    if in_chain:
        return _publish(client, version=0, pos=encode_slot(backup), to_pos=encode_slot(primary), as_head=False)
    return _publish(client, version=1, pos=[encode_slot(backup)], to_pos=encode_slot(primary))


def send_unlink(client: Any, slot: Slot) -> str | None:
    """Gleiche Quelle und gleiches Ziel ohne ``as_head`` löst das Fach aus seiner Kette."""
    return _publish(client, version=0, pos=encode_slot(slot), to_pos=encode_slot(slot), as_head=False)


def manual_links(state: Any) -> list[tuple[Slot, Slot]]:
    """Die von Hand festgelegten Paare ``(leeres Fach, Ersatz)`` in der Reihenfolge des Druckers."""
    links = []
    for chain in getattr(state, "refill_chains", None) or []:
        for before, after in itertools.pairwise(chain):
            if after["manual"]:
                links.append(((before["ams_id"], before["tray_id"]), (after["ams_id"], after["tray_id"])))
    return links
