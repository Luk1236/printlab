"""Zuordnung von AMS-Fächern und Düsen: falsche Werte müssen zu „nichts senden“ führen, nie zu einer falschen Düse."""

import pytest

from backend.app.services.bambu_mapping import (
    apply_tray_exist_bits,
    is_printer_status_frame,
    normalize_am_unit_id,
    parse_ams_filament_backup_from_cfg,
    rack_position_to_nozzle_id,
    resolve_external_spools_in_mapping,
    resolve_rack_nozzle_mapping,
    resolve_rack_plan_mapping,
    wire_tray_color,
)


@pytest.mark.parametrize(
    ("raw", "expected"), [("40000", True), ("0", False), ("", None), (None, None), (262144, None), ("xyz", None)]
)
def test_filament_backup_flag(raw, expected):
    assert parse_ams_filament_backup_from_cfg(raw) is expected


@pytest.mark.parametrize(
    ("frame", "expected"), [({}, True), ({"command": "push_status"}, True), ({"command": "project_file"}, False)]
)
def test_own_request_is_not_read_back_as_status(frame, expected):
    assert is_printer_status_frame(frame) is expected


def test_unit_id_and_colour():
    assert [normalize_am_unit_id(i) for i in (0, 3, 16, 128)] == [0, 3, 6, 128]
    assert wire_tray_color(" #09ff00ff ") == "09FF00FF"
    assert wire_tray_color(None) == ""


class TestExternalSpool:
    EXTERNAL = {"ams_id": 255, "slot_id": 0}
    UNMAPPED = {"ams_id": 255, "slot_id": 255}

    def test_external_spool_is_restored(self):
        flat, detail = [-1, 2, -1], [self.EXTERNAL, {"ams_id": 0, "slot_id": 2}, self.UNMAPPED]
        assert resolve_external_spools_in_mapping(flat, detail, False) == [254, 2, -1]
        assert resolve_external_spools_in_mapping(flat, detail, True) == [255, 2, -1]
        assert flat == [-1, 2, -1]

    @pytest.mark.parametrize("detail", [None, [], [EXTERNAL, EXTERNAL], ["kaputt"], [{"ams_id": 1, "slot_id": 0}]])
    def test_unusable_detail_changes_nothing(self, detail):
        assert resolve_external_spools_in_mapping([-1], detail, False) == [-1]


class TestTrayExistBits:
    @staticmethod
    def _unit(ams_id, slots=4):
        return {"id": ams_id, "tray": [{"id": str(i), "tray_type": "PLA", "remain": 50} for i in range(slots)]}

    @pytest.mark.parametrize(
        ("ams_id", "slots", "bits", "present"),
        [
            ("0", 4, "5", [True, False, True, False]),
            (1, 4, "f0", [True] * 4),
            (128, 1, "10000", [True]),
            (129, 1, "10000", [False]),
            (16, 4, "1000000", [True, False, False, False]),
            (6, 4, "1000000", [True, False, False, False]),
        ],
    )
    def test_the_right_bit_belongs_to_each_slot(self, ams_id, slots, bits, present):
        unit = self._unit(ams_id, slots)
        cleared = apply_tray_exist_bits([unit], bits, annotate_exists=True, log_label="T")
        assert [t["exists"] for t in unit["tray"]] == present
        assert [t["tray_type"] == "PLA" for t in unit["tray"]] == present
        assert cleared == present.count(False)

    def test_empty_slot_is_fully_wiped_but_not_annotated_by_default(self):
        unit = self._unit(0, 1)
        apply_tray_exist_bits([unit], "2")
        tray = unit["tray"][0]
        assert (tray["state"], tray["remain"], tray["tag_uid"]) == (9, 0, "0" * 16)
        assert "exists" not in tray

    @pytest.mark.parametrize("bits", [None, "", "zz"])
    def test_unreadable_bits_change_nothing(self, bits):
        unit = self._unit(0)
        assert apply_tray_exist_bits([unit], bits) == 0
        assert unit == self._unit(0)

    def test_shutdown_pattern_is_ignored_but_a_real_empty_ams_is_not(self):
        unit = self._unit(0)
        assert apply_tray_exist_bits([unit], "0", power_on_flag=False) == 0
        assert apply_tray_exist_bits([unit], "0", power_on_flag=True) == 4

    def test_malformed_units_are_skipped(self):
        units = [None, {}, {"id": "x"}, {"id": 1.5}, {"id": 40, "tray": [{"id": 0, "tray_type": "PLA"}]}]
        units.append({"id": 0, "tray": [None, {}, {"id": "x"}, {"id": 1.5}]})
        assert apply_tray_exist_bits(units, "2") == 0
        assert apply_tray_exist_bits("kaputt", "1") == 0


class TestSingleRackNozzle:
    def test_rack_and_fixed_hotend(self):
        wire = resolve_rack_nozzle_mapping([0, None, -1, 1], 17)
        assert wire[:4] == [17, -1, -1, 1]
        assert len(wire) == 32
        assert set(wire[4:]) == {-1}

    @pytest.mark.parametrize(
        ("slots", "nozzle"),
        [
            ([], 17),
            (None, 17),
            ([0] * 33, 17),
            ([0], None),
            ([0], True),
            ([0], 1),
            ([1, 1], 17),
            ([0, 2], 17),
            ([0, "1"], 17),
            ([0, True], 17),
        ],
    )
    def test_any_doubt_lets_the_firmware_choose(self, slots, nozzle):
        assert resolve_rack_nozzle_mapping(slots, nozzle) is None


@pytest.mark.parametrize(("position", "nozzle"), [(1, 16), (6, 21), (0, None), (7, None), (True, None), ("1", None)])
def test_rack_position(position, nozzle):
    assert rack_position_to_nozzle_id(position) == nozzle


class TestRackPlan:
    @staticmethod
    def _slot(position, diameter="0.4", kind="HS", colour=""):
        return {"id": 15 + position, "diameter": diameter, "type": kind, "filament_color": colour}

    @staticmethod
    def _group(on_rack=True, diameter="0.40", volume="Standard", colour=""):
        return {"on_rack": on_rack, "nozzle_diameter": diameter, "volume_type": volume, "filament_color": colour}

    def _plan(self, slots, groups, choice=None, rack=()):
        return resolve_rack_plan_mapping(slots, groups, choice or {}, list(rack))

    def test_explicit_choice_wins_over_automatic(self):
        rack = [self._slot(1), self._slot(2)]
        wire, reason = self._plan(
            [0, 1, 2, -1], {0: self._group(), 1: self._group(), 2: self._group(False)}, {1: 1}, rack
        )
        assert reason is None
        assert wire[:4] == [17, 16, 1, -1]

    def test_automatic_prefers_the_matching_colour(self):
        rack = [self._slot(1, colour="FF0000FF"), self._slot(3, colour="#00ff00ff")]
        wire, _ = self._plan([0], {0: self._group(colour="#00FF00")}, rack=rack)
        assert wire[0] == 18

    def test_wrong_diameter_or_flow_is_never_chosen(self):
        rack = [self._slot(1, diameter="0.2"), self._slot(2, kind="HH01"), self._slot(3, diameter="", kind="")]
        wire, reason = self._plan([0], {0: self._group()}, rack=rack)
        assert wire is None
        assert "no free rack position" in reason
        wire, _ = self._plan([0], {0: self._group(volume="High Flow")}, rack=rack)
        assert wire[0] == 17

    def test_mounted_nozzle_fills_the_single_gap(self):
        carriage = {"id": 0, "diameter": "0.4", "type": "HS"}
        rack = [self._slot(p, diameter="0.2") for p in (1, 3, 4, 5, 6)] + [carriage, None, {"id": "x"}]
        assert self._plan([0], {0: self._group()}, rack=rack)[0][0] == 17
        # Zwei Lücken sind nicht eindeutig, also wird nichts geraten.
        assert self._plan([0], {0: self._group()}, rack=rack[1:])[0] is None

    @pytest.mark.parametrize(
        ("slots", "choice", "text"),
        [
            ([], {}, "no filament slots"),
            ([0] * 33, {}, "33 filament slots"),
            ([0], {0: 9}, "does not exist"),
            ([0, 1], {0: 1, 1: 1}, "more than one"),
            ([0], {0: 5}, "reports nothing"),
            ([0], {0: 2}, "the plate needs"),
            ([0, 7], {}, "does not describe"),
            ([-1, True], {}, "assigns no filament"),
        ],
    )
    def test_every_refusal_names_its_reason(self, slots, choice, text):
        rack = [self._slot(1), self._slot(2, diameter="0.6"), self._slot(3)]
        wire, reason = self._plan(slots, {0: self._group(), 1: self._group()}, choice, rack)
        assert wire is None
        assert text in reason
