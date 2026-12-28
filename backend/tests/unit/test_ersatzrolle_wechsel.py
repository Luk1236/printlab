"""Festgelegte Ersatzrollen im Protokoll der Fächer: Aufteilung des Verbrauchs und Erkennen des Wechsels."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from backend.app.services import spool_backup
from backend.app.utils.tray_split import backup_switch, single_slot_backup_start, slot_tray_changes

BLACK, RED, YELLOW = ("PLA", "000000"), ("PLA", "FF0000"), ("PLA", "FFFF00")
FIL = {0: YELLOW, 1: RED, 2: RED, 3: BLACK}
MAPPING, SLOTS = [3, 0], [1, 2]


class TestSplit:
    def test_the_link_names_the_slot_even_after_another_colour(self):
        """Fach 3 wurde beim Laden leer: Vor der Ersatzrolle steht im Protokoll das Fach der anderen Farbe."""
        log = [(3, 0), (0, 39), (2, 40), (0, 41), (2, 42)]
        assert slot_tray_changes(log, MAPPING, SLOTS, FIL, None, {2: 3}) == ({1: [(3, 0), (2, 40)]}, None)

    def test_without_a_link_another_colour_stays_with_the_mapping(self):
        per_slot, reason = slot_tray_changes([(3, 0), (2, 40)], MAPPING, SLOTS, FIL)
        assert per_slot == {} and reason

    def test_a_chain_of_backups(self):
        log = [(3, 0), (0, 10), (3, 11), (2, 40), (0, 50), (1, 60)]
        assert slot_tray_changes(log, MAPPING, SLOTS, FIL, None, {2: 3, 1: 2}) == (
            {1: [(3, 0), (2, 40), (1, 60)]},
            None,
        )

    def test_a_backup_left_loaded_from_the_previous_print(self):
        log = [(2, 0), (3, 0), (0, 10), (3, 11), (2, 40)]
        assert slot_tray_changes(log, MAPPING, SLOTS, FIL, None, {2: 3}) == ({1: [(3, 0), (2, 40)]}, None)

    def test_a_backup_that_is_also_printed_itself_keeps_its_slot(self):
        """Fach 0 druckt selbst und springt für Fach 3 ein: Der Verbrauch lässt sich nicht trennen."""
        assert slot_tray_changes([(3, 0), (0, 10), (3, 11), (0, 40)], MAPPING, SLOTS, FIL, None, {0: 3}) == ({}, None)

    def test_links_in_a_circle_end(self):
        assert backup_switch([(3, 0), (1, 5)], [3], {}, {1: 2, 2: 1}) == 3

    def test_single_filament_empty_from_the_start(self):
        assert single_slot_backup_start([(2, 1)], 1, [3], FIL, None, {2: 3}) == [(3, 0), (2, 1)]
        assert single_slot_backup_start([(2, 1)], 1, [3], FIL) == [(2, 1)]


@pytest.mark.parametrize(
    ("log", "mapping", "filaments", "links", "expected"),
    [
        ([(3, 0), (2, 40)], [3], FIL, {2: 3}, 3),
        ([(3, 0), (2, 40)], None, FIL, {2: 3}, 3),  # aus dem Slicer gestartet, keine Zuordnung bekannt
        ([(3, 0), (2, 40), (1, 60)], [3], FIL, {2: 3, 1: 2}, 2),  # nächstes Glied der Kette
        ([(2, 1)], [3], FIL, {2: 3}, 3),  # von Anfang an leer
        ([(3, 0), (2, 40)], [3], {}, {}, 3),  # gleiches Filament ohne Festlegung, leeres Fach meldet nichts
        ([(3, 0), (2, 40)], [3], FIL, {}, None),  # andere Farbe von Hand geladen
        ([(3, 0), (0, 10)], [3, 0], FIL, {0: 3}, None),  # normaler Farbwechsel
        ([(3, 0), (2, 40), (0, 41), (2, 42)], [3, 0], FIL, {2: 3}, None),  # schon gemeldet
        ([(3, 0), (254, 40)], [3], {}, {}, None),  # Halter außen
        ([(3, 0)], [3], FIL, {}, None),
        ([], [3], FIL, {}, None),
    ],
)
def test_backup_switch(log, mapping, filaments, links, expected):
    assert backup_switch(log, mapping, filaments, links) == expected


def test_backup_trays_reads_both_kinds_of_links():
    state = SimpleNamespace(
        refill_chains=[
            [{"ams_id": 0, "tray_id": 3, "manual": False}, {"ams_id": 0, "tray_id": 2, "manual": True}],
        ]
    )
    stored = [{"primary": {"ams_id": 1, "tray_id": 0}, "backup": {"ams_id": 128, "tray_id": 0}}]
    with (
        patch.object(spool_backup.printer_manager, "get_status", return_value=state),
        patch.object(spool_backup.store, "links", return_value=stored),
    ):
        assert spool_backup.backup_trays(1) == {2: 3, 128: 4}
