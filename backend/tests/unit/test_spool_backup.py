"""Ersatzrolle je AMS-Fach: Druckerbefehl, Angleichen der Fachdaten, Zurückstellen."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.app.services import ams_refill, spool_backup
from backend.app.services.bambu_mqtt_types import PrinterState
from backend.app.services.filament_deficit import SlotMaterial
from backend.app.services.spool_backup import SpoolBackupError

WHITE = {
    "tray_info_idx": "GFL99",
    "tray_type": "PLA",
    "tray_sub_brands": "PLA",
    "tray_color": "FFFFFFFF",
    "nozzle_temp_min": "190",
    "nozzle_temp_max": "230",
}
BLACK = {**WHITE, "tray_info_idx": "GFL96", "tray_color": "000000FF"}
PETG = {**WHITE, "tray_info_idx": "GFG99", "tray_type": "PETG"}
CHIP = {**BLACK, "tray_uuid": "0123456789ABCDEF0123456789ABCDEF"}


class Client:
    """Drucker, der Fachdaten übernimmt und ``refill`` beantwortet."""

    def __init__(self, trays, manual=False, result=0):
        self.state = PrinterState()
        self.state.connected = True
        self.state.ams_filament_backup = True
        self.state.refill_manual = manual
        self.state.raw_data = {"ams": [{"id": 0, "tray": [{"id": i, **t} for i, t in enumerate(trays)]}]}
        self.topic_publish = "x"
        self.result = result
        self.published = []
        self.accepts = True
        self._client = MagicMock()
        self._client.publish.side_effect = self._publish
        self.extrusion_cali_sel = MagicMock(return_value=True)

    def _publish(self, _topic, payload, qos=0):
        command = json.loads(payload)["print"]
        self.published.append(command)
        if self.result is not None:
            answer = {**command, "result": self.result}
            ams_refill.note_report(self.state, answer)

    def set_ams_filament_backup(self, enabled):
        self.state.ams_filament_backup = enabled
        return True

    def ams_set_filament_setting(self, ams_id, tray_id, setting_id="", **values):
        if self.accepts:
            self.tray(tray_id).update(values)
        return True

    def tray(self, index):
        return self.state.raw_data["ams"][0]["tray"][index]


@pytest.fixture
def printer(tmp_path, monkeypatch):
    def connect(*trays, **kwargs):
        client = Client(trays, **kwargs)
        monkeypatch.setattr(spool_backup.printer_manager, "get_client", lambda _id: client)
        monkeypatch.setattr(spool_backup.printer_manager, "get_status", lambda _id: client.state)
        monkeypatch.setattr(spool_backup.printer_manager, "get_model", lambda _id: "P2S")
        return client

    monkeypatch.setattr(spool_backup, "store", spool_backup._Store(tmp_path / "spool_backup.json"))
    monkeypatch.setattr(spool_backup, "CONFIRM_SECONDS", 0.05)
    monkeypatch.setattr(spool_backup, "_POLL_SECONDS", 0.01)
    return connect


@pytest.fixture
def db():
    return MagicMock(scalar=AsyncMock(return_value=None), commit=AsyncMock())


# ── Protokoll ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("fun2", "expected"), [("6000000", True), ("2000000", False), ("4000000", False), ("0", False)]
)
def test_manual_choice_needs_both_flags(fun2, expected):
    state = PrinterState()
    ams_refill.note_report(state, {"command": "push_status", "fun2": fun2})
    assert state.refill_manual is expected


def test_unreadable_flags_are_ignored():
    state = PrinterState()
    ams_refill.note_report(state, {"fun2": "kaputt"})
    assert state.refill_manual is False


def test_chains_are_read_in_order():
    state = PrinterState()
    chain = {"spool": [{"pos": 0, "ext": 0}, {"pos": 2, "ext": 1}, {"pos": 256, "ext": 0}]}
    ams_refill.note_report(state, {"RefillInfo": [chain]})
    assert ams_refill.manual_links(state) == [((0, 0), (0, 2))]
    ams_refill.note_report(state, {"RefillInfo": None})
    assert state.refill_chains == []


def test_our_own_command_echo_is_not_taken_as_state():
    state = PrinterState()
    ams_refill.note_report(state, {"command": "project_file", "fun2": "6000000"})
    assert state.refill_manual is False


def test_confirmed_groups():
    state = PrinterState()
    assert ams_refill.confirmed(state, (0, 0), (0, 2)) is None
    ams_refill.note_report(state, {"device": {"extruder": {"info": [{"id": 0, "filam_bak": [0b101]}]}}})
    assert ams_refill.confirmed(state, (0, 0), (0, 2)) is True
    assert ams_refill.confirmed(state, (0, 0), (0, 1)) is False


# ── Weg 1: Drucker verwaltet die Ersatzrolle ─────────────────────────


async def test_printer_side_link_keeps_the_slot_data(printer, db):
    client = printer(WHITE, BLACK, manual=True)
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    assert client.published == [
        {
            "command": "refill",
            "sequence_id": client.published[0]["sequence_id"],
            "refill_command": 3,
            "version": 1,
            "pos": [1],
            "to_pos": 0,
        }
    ]
    assert client.tray(1)["tray_color"] == "000000FF"


async def test_printer_side_link_extends_an_existing_chain(printer, db):
    client = printer(WHITE, BLACK, BLACK, manual=True)
    client.state.refill_chains = [
        [{"ams_id": 0, "tray_id": 0, "manual": False}, {"ams_id": 0, "tray_id": 1, "manual": True}]
    ]
    await spool_backup.assign(db, 1, (0, 0), (0, 2))
    assert (client.published[0]["pos"], client.published[0]["to_pos"], client.published[0]["as_head"]) == (2, 0, False)


@pytest.mark.parametrize(
    ("result", "code"), [(-5, "slot_empty"), (-2, "backup_off"), (-99, "rejected"), (None, "no_answer")]
)
async def test_printer_refusal_is_reported(printer, db, result, code):
    printer(WHITE, BLACK, manual=True, result=result)
    with pytest.raises(SpoolBackupError) as error:
        await spool_backup.assign(db, 1, (0, 0), (0, 1))
    assert error.value.code == code


async def test_printer_side_link_is_removed(printer, db):
    client = printer(WHITE, BLACK, manual=True)
    client.state.refill_chains = [
        [{"ams_id": 0, "tray_id": 0, "manual": False}, {"ams_id": 0, "tray_id": 1, "manual": True}]
    ]
    await spool_backup.remove(db, 1, (0, 1))
    assert (client.published[0]["pos"], client.published[0]["to_pos"], client.published[0]["as_head"]) == (1, 1, False)


# ── Weg 2: Fachdaten angleichen ──────────────────────────────────────


async def test_matching_copies_and_restores_the_slot(printer, db):
    client = printer({**WHITE, "cali_idx": 4}, BLACK)
    client.state.ams_filament_backup = False
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    assert (client.tray(1)["tray_info_idx"], client.tray(1)["tray_color"]) == ("GFL99", "FFFFFFFF")
    assert client.state.ams_filament_backup is True
    assert client.extrusion_cali_sel.call_args.kwargs["cali_idx"] == 4
    link = spool_backup.links(1)[0]
    assert (link["kind"], link["active"]) == ("matched", True)

    await spool_backup.remove(db, 1, (0, 1))
    assert (client.tray(1)["tray_info_idx"], client.tray(1)["tray_color"]) == ("GFL96", "000000FF")
    assert spool_backup.links(1) == []


async def test_matching_moves_the_inventory_fingerprint(printer, db):
    printer(WHITE, BLACK)
    row = SimpleNamespace(fingerprint_color="000000FF", fingerprint_type="PLA")
    db.scalar.return_value = row
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    assert row.fingerprint_color == "FFFFFFFF"


async def test_failed_matching_leaves_nothing_behind(printer, db):
    client = printer(WHITE, BLACK)
    client.accepts = False
    row = SimpleNamespace(fingerprint_color="000000FF", fingerprint_type="PLA")
    db.scalar.return_value = row
    with pytest.raises(SpoolBackupError, match="no_answer"):
        await spool_backup.assign(db, 1, (0, 0), (0, 1))
    assert spool_backup.links(1) == []
    assert row.fingerprint_color == "000000FF"


async def test_identical_slots_need_no_change(printer, db):
    client = printer(WHITE, WHITE)
    client.ams_set_filament_setting = MagicMock()
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    client.ams_set_filament_setting.assert_not_called()


async def test_foreign_spool_is_not_overwritten_on_removal(printer, db):
    client = printer(WHITE, BLACK)
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    client.tray(1).update(PETG)
    assert spool_backup.links(1)[0]["active"] is False
    await spool_backup.remove(db, 1, (0, 1))
    assert client.tray(1)["tray_info_idx"] == "GFG99"


@pytest.mark.parametrize(
    ("trays", "pair", "code"),
    [
        ((WHITE, PETG), ((0, 0), (0, 1)), "material"),
        ((WHITE, CHIP), ((0, 0), (0, 1)), "chip"),
        ((WHITE, {}), ((0, 0), (0, 1)), "slot_empty"),
        ((WHITE, BLACK), ((0, 0), (0, 0)), "same_slot"),
        (({**WHITE, "tray_info_idx": ""}, BLACK), ((0, 0), (0, 1)), "no_profile"),
    ],
)
async def test_refusals(printer, db, trays, pair, code):
    printer(*trays)
    with pytest.raises(SpoolBackupError) as error:
        await spool_backup.assign(db, 1, *pair)
    assert error.value.code == code
    assert spool_backup.links(1) == []


async def test_slot_in_use_is_not_changed(printer, db):
    client = printer(WHITE, BLACK)
    client.state.state, client.state.tray_now = "RUNNING", 1
    with pytest.raises(SpoolBackupError, match="in_use"):
        await spool_backup.assign(db, 1, (0, 0), (0, 1))


async def test_offline_printer(printer, db):
    printer(WHITE, BLACK).state.connected = False
    with pytest.raises(SpoolBackupError, match="offline"):
        await spool_backup.assign(db, 1, (0, 0), (0, 1))


# ── Restfilament ─────────────────────────────────────────────────────


def _material(tray, key):
    return SlotMaterial(
        ams_id=0, tray_id=tray, global_tray_id=tray, material_key=key, remaining_grams=100.0, extruder=0
    )


async def test_linked_spools_share_their_stock(printer, db):
    printer(WHITE, BLACK, BLACK)
    await spool_backup.assign(db, 1, (0, 0), (0, 1))
    pooled = spool_backup.pool_linked_slots(1, [_material(0, "a"), _material(1, "b"), _material(2, "c")])
    assert [m.material_key for m in pooled] == ["a", "a", "c"]


async def test_unlinked_spools_stay_apart(printer):
    printer(WHITE, BLACK)
    materials = [_material(0, "a"), _material(1, "b")]
    assert spool_backup.pool_linked_slots(1, materials) == materials
