"""Druckerbefehle: Was wirklich über MQTT hinausgeht, und wann nichts hinausgehen darf."""

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.app.services.bambu_mqtt import BambuMQTTClient


@pytest.fixture
def client():
    c = BambuMQTTClient(ip_address="192.0.2.10", serial_number="TESTSERIAL", access_code="00000000", model="P2S")
    c._client = MagicMock()
    c.state.connected = True
    return c


def sent(client) -> list[dict]:
    return [json.loads(call.args[1]) for call in client._client.publish.call_args_list]


def only(client) -> dict:
    messages = sent(client)
    assert len(messages) == 1
    return messages[0]


FILAMENT = {
    "tray_info_idx": "GFL05",
    "tray_type": "PLA",
    "tray_sub_brands": "PLA Basic",
    "tray_color": "#ff00aaff",
    "nozzle_temp_min": 190,
    "nozzle_temp_max": 230,
}

COMMANDS = {
    "pause": lambda c: c.pause_print(),
    "resume": lambda c: c.resume_print(),
    "stop": lambda c: c.stop_print(),
    "motors_off": lambda c: c.disable_motors(),
    "motors_on": lambda c: c.enable_motors(),
    "clear_hms": lambda c: c.clear_hms_errors(),
    "skip": lambda c: c.skip_objects([1]),
    "gcode": lambda c: c.send_gcode("G28"),
    "bed": lambda c: c.set_bed_temperature(60),
    "nozzle": lambda c: c.set_nozzle_temperature(200),
    "chamber": lambda c: c.set_chamber_temperature(40),
    "speed": lambda c: c.set_print_speed(2),
    "fan": lambda c: c.set_part_fan(100),
    "airduct": lambda c: c.set_airduct_mode("cooling"),
    "light": lambda c: c.set_chamber_light(True),
    "extruder": lambda c: c.select_extruder(0),
    "home": lambda c: c.home_axes(),
    "move": lambda c: c.move_axis("X", 1),
    "load": lambda c: c.ams_load_filament(0),
    "unload": lambda c: c.ams_unload_filament(),
    "ams_control": lambda c: c.ams_control("resume"),
    "filament": lambda c: c.ams_set_filament_setting(0, 0, **FILAMENT),
    "reset_slot": lambda c: c.reset_ams_slot(0, 0),
    "cali_sel": lambda c: c.extrusion_cali_sel(0, 0, 1, "GFL05"),
    "cali_set": lambda c: c.extrusion_cali_set(0, 0.02),
    "timelapse": lambda c: c.set_timelapse(True),
    "liveview": lambda c: c.set_liveview(True),
}


@pytest.mark.parametrize("name", COMMANDS)
def test_nothing_is_sent_while_offline(client, name):
    client.state.connected = False
    client.state.state = "RUNNING"
    assert COMMANDS[name](client) is False
    client._client.publish.assert_not_called()


@pytest.mark.parametrize("name", [n for n in COMMANDS if n != "skip"])
def test_every_command_is_sent_reliably_to_the_request_topic(client, name):
    assert COMMANDS[name](client) is True
    assert client._client.publish.called
    for call in client._client.publish.call_args_list:
        assert call.args[0] == client.topic_publish
        assert call.kwargs["qos"] == 1


def test_clear_hms_errors_also_empties_the_local_list(client):
    client.state.hms_errors = [object()]
    client.clear_hms_errors()
    assert only(client)["print"]["command"] == "clean_print_error"
    assert client.state.hms_errors == []


class TestSkipObjects:
    def test_only_during_a_print(self, client):
        client.state.state = "IDLE"
        assert client.skip_objects([5]) is False
        client._client.publish.assert_not_called()

    @pytest.mark.parametrize("ids", [[], ["abc"], [None]])
    def test_unusable_ids_are_refused(self, client, ids):
        client.state.state = "RUNNING"
        assert client.skip_objects(ids) is False
        client._client.publish.assert_not_called()

    def test_ids_are_sent_as_numbers_and_remembered_once(self, client):
        client.state.state = "PAUSE"
        client.state.skipped_objects = [7]
        assert client.skip_objects(["7", 9]) is True
        assert only(client)["print"]["obj_list"] == [7, 9]
        assert client.state.skipped_objects == [7, 9]


class TestTemperatures:
    def test_left_nozzle_target_is_tracked_locally(self, client):
        client.set_nozzle_temperature(210, nozzle=1)
        assert only(client)["print"]["param"] == "M104 T1 S210"
        assert client.state.temperatures["nozzle_target"] == 210.0

    def test_right_nozzle_target_comes_from_the_printer(self, client):
        client.state.temperatures.pop("nozzle_target", None)
        client.set_nozzle_temperature(210)
        assert "nozzle_target" not in client.state.temperatures

    @pytest.mark.parametrize(("current", "target", "heating"), [(25, 60, True), (65, 60, False), (25, 0, False)])
    def test_chamber_heating_flag(self, client, current, target, heating):
        client.state.temperatures["chamber"] = current
        client.set_chamber_temperature(target)
        assert client.state.temperatures["chamber_target"] == float(target)
        assert client.state.temperatures["chamber_heating"] is heating


class TestInvalidInput:
    @pytest.mark.parametrize(
        "call",
        [
            lambda c: c.set_print_speed(5),
            lambda c: c.set_fan_speed(4, 100),
            lambda c: c.select_extruder(2),
            lambda c: c.move_axis("E", 1),
            lambda c: c.ams_control("explode"),
        ],
    )
    def test_is_refused_without_sending(self, client, call):
        assert call(client) is False
        client._client.publish.assert_not_called()

    @pytest.mark.parametrize(("speed", "expected"), [(-5, 0), (999, 255), (128, 128)])
    def test_fan_speed_is_clamped(self, client, speed, expected):
        client.set_left_aux_fan(speed)
        assert only(client)["print"]["param"] == f"M106 P10 S{expected}"


def test_stop_is_the_plain_stop_command(client):
    assert client.stop_print() is True
    assert only(client) == {"print": {"command": "stop", "sequence_id": "0"}}


@pytest.mark.parametrize(
    ("call", "index"),
    [
        (lambda c: c.set_part_fan(255), 1),
        (lambda c: c.set_aux_fan(255), 2),
        (lambda c: c.set_chamber_fan(255), 3),
        (lambda c: c.set_left_aux_fan(255), 10),
    ],
)
def test_each_fan_has_its_own_index(client, call, index):
    call(client)
    assert only(client)["print"]["param"].strip() == f"M106 P{index} S255"


def test_motors_are_switched_with_the_matching_gcode(client):
    client.disable_motors()
    client.enable_motors()
    assert [message["print"]["param"].strip() for message in sent(client)] == ["M18", "M17"]


def test_home_always_runs_the_full_safe_sequence(client):
    """``G28 Z`` ohne Parken kann das Bett in den Druckkopf fahren (#1052)."""
    client.home_axes("Z")
    assert only(client)["print"]["param"] == "G28"


def test_move_axis_returns_to_absolute_mode(client):
    client.move_axis("z", -2.5, 600)
    assert only(client)["print"]["param"] == "G91\nG0 Z-2.50 F600\nG90"


def test_chamber_light_switches_both_lamps(client):
    client.set_chamber_light(False)
    messages = [m["system"] for m in sent(client)]
    assert [m["led_node"] for m in messages] == ["chamber_light", "chamber_light2"]
    assert {m["led_mode"] for m in messages} == {"off"}


class TestLoadAndUnload:
    @pytest.mark.parametrize(
        ("tray", "ams", "slot", "target"),
        [(0, 0, 0, 0), (6, 1, 2, 6), (254, 255, 254, 254), (25, 16, 1, 65)],
    )
    def test_load_addresses_the_slot(self, client, tray, ams, slot, target):
        client.ams_load_filament(tray)
        command = only(client)["print"]
        assert (command["ams_id"], command["slot_id"], command["target"]) == (ams, slot, target)
        assert command["curr_temp"] == command["tar_temp"] == -1
        assert "extruder_id" not in command
        assert client.state.pending_tray_target == tray

    @pytest.mark.parametrize(("nozzle", "expected"), [(25, 215), (240, 240), (None, 215)])
    def test_right_external_spool_names_a_printing_temperature(self, client, nozzle, expected):
        client.state.temperatures["nozzle_2"] = nozzle
        client.ams_load_filament(255, extruder_id=0)
        command = only(client)["print"]
        assert command["slot_id"] == 0
        assert command["curr_temp"] == command["tar_temp"] == expected
        assert command["extruder_id"] == 0

    @pytest.mark.parametrize(("tray_now", "ams"), [(5, 1), (254, 255), (255, 255), (26, 16)])
    def test_unload_uses_the_loaded_tray(self, client, tray_now, ams):
        client.state.tray_now = tray_now
        client.state.temperatures["nozzle"] = 30
        client.state.pending_tray_target = 3
        client.ams_unload_filament()
        command = only(client)["print"]
        assert (command["ams_id"], command["slot_id"], command["target"]) == (ams, 255, 255)
        assert command["curr_temp"] == 210
        assert client.state.pending_tray_target is None

    def test_dual_nozzle_refuses_to_unload_a_slot_nobody_holds(self, client):
        client._is_dual_nozzle = True
        held = SimpleNamespace(holds=lambda ams, slot: (ams, slot) == (1, 2))
        client.state.extruder_slots = {0: held}
        assert client.ams_unload_filament(3) is False
        client._client.publish.assert_not_called()
        assert client.ams_unload_filament(6) is True

    def test_single_nozzle_never_runs_the_holder_check(self, client):
        client._is_dual_nozzle = False
        client.state.extruder_slots = {0: SimpleNamespace(holds=lambda *_: False)}
        assert client.ams_unload_filament(3) is True


class TestSlotAddressing:
    CASES = [
        # ams, slot, zwei externe Fächer?, (ams, tray, slot) Einstellung, (ams, tray, slot) Kalibrierung
        (1, 2, False, (1, 2, 2), (1, 6, 2)),
        (128, 0, False, (128, 0, 0), (128, 0, 0)),
        (255, 0, False, (255, 254, 0), (254, 254, 0)),
        (255, 1, True, (255, 0, 0), (255, 255, 0)),
        (6, 3, False, (16, 3, 3), (16, 67, 3)),
    ]

    @staticmethod
    def _address(command):
        return command["ams_id"], command["tray_id"], command["slot_id"]

    @pytest.mark.parametrize(("ams", "slot", "dual", "setting", "cali"), CASES)
    def test_setting_reset_and_calibration(self, client, ams, slot, dual, setting, cali):
        client.state.raw_data = {"vt_tray": [{}, {}] if dual else [{}]}
        client.ams_set_filament_setting(ams, slot, **FILAMENT)
        client.reset_ams_slot(ams, slot)
        client.extrusion_cali_sel(ams, slot, 4, "GFL05")
        first, second, third = (m["print"] for m in sent(client))
        assert self._address(first) == setting
        assert self._address(second) == setting
        assert self._address(third) == cali
        assert "setting_id" not in third

    def test_colour_is_uppercase_and_setting_id_optional(self, client):
        client.ams_set_filament_setting(0, 0, **FILAMENT)
        client.ams_set_filament_setting(0, 0, **FILAMENT, setting_id="GFSL05_07")
        first, second = (m["print"] for m in sent(client))
        assert first["tray_color"] == "FF00AAFF"
        assert "setting_id" not in first
        assert second["setting_id"] == "GFSL05_07"

    def test_reset_clears_everything(self, client):
        client.reset_ams_slot(0, 1)
        command = only(client)["print"]
        assert command["tray_type"] == command["tray_info_idx"] == ""
        assert command["tray_color"] == "00000000"


def test_k_value_is_written_with_a_fresh_sequence_id(client):
    client.extrusion_cali_set(25, 0.0215, nozzle_diameter="0.6", name="Test")
    client.extrusion_cali_set(3, 0.02)
    first, second = (m["print"] for m in sent(client))
    entry = first["filaments"][0]
    assert entry["k_value"] == "0.021500"
    assert entry["nozzle_id"] == "HS00-0.6"
    assert entry["tray_id"] == 65
    assert second["filaments"][0]["tray_id"] == 3
    assert first["sequence_id"] != second["sequence_id"]


class TestRfidRefresh:
    @pytest.fixture(autouse=True)
    def _quick(self, client):
        client._rfid_ack_timeout = 0.2
        client.state.tray_now = 255

    @staticmethod
    def _answer(client, *results):
        """Der Drucker antwortet der Reihe nach mit den genannten Ergebnissen."""
        pending = list(results)

        def publish(_topic, payload, qos):
            seq = json.loads(payload)["print"]["sequence_id"]
            if pending:
                client._pending_rfid_acks[seq] = pending.pop(0)

        client._client.publish.side_effect = publish

    async def test_offline(self, client):
        client.state.connected = False
        assert (await client.ams_refresh_tray(0, 0))[0] is False

    @pytest.mark.parametrize(("tray_now", "text"), [(254, "external spool"), (5, "AMS 2 slot 2"), (128, "tray 128")])
    async def test_refused_while_filament_is_loaded(self, client, tray_now, text):
        client.state.tray_now = tray_now
        ok, message = await client.ams_refresh_tray(0, 0)
        assert ok is False
        assert text in message
        client._client.publish.assert_not_called()

    async def test_accepted_and_silence_both_count_as_sent(self, client):
        self._answer(client, {"result": "success"})
        assert (await client.ams_refresh_tray(1, 2))[0] is True
        assert (await client.ams_refresh_tray(1, 2))[0] is True
        assert client._pending_rfid_acks == {}

    async def test_new_model_reports_the_refusal(self, client):
        self._answer(client, {"result": "FAIL", "reason": "ERROR STATE"})
        ok, message = await client.ams_refresh_tray(1, 2)
        assert ok is False
        assert "ERROR STATE" in message
        assert len(sent(client)) == 1

    async def test_old_model_falls_back_to_the_legacy_command(self, client, monkeypatch):
        monkeypatch.setattr("backend.app.utils.printer_models.uses_legacy_rfid_refresh", lambda model: True)
        self._answer(client, {"result": "fail"}, {"result": "success"})
        assert (await client.ams_refresh_tray(1, 2))[0] is True
        assert sent(client)[1]["print"]["param"] == "M620 R6\n"

    async def test_never_falls_back_during_a_print(self, client, monkeypatch):
        monkeypatch.setattr("backend.app.utils.printer_models.uses_legacy_rfid_refresh", lambda model: True)
        client.state.state = "RUNNING"
        self._answer(client, {"result": "fail"})
        assert (await client.ams_refresh_tray(1, 2))[0] is False
        assert len(sent(client)) == 1

    async def test_two_refreshes_do_not_mix_up_their_answers(self, client):
        self._answer(client, {"result": "success"}, {"result": "fail", "reason": "BUSY"})
        first, second = await asyncio.gather(client.ams_refresh_tray(0, 0), client.ams_refresh_tray(0, 1))
        assert (first[0], second[0]) == (True, False)


@pytest.mark.parametrize(
    ("enable", "gcode", "control"), [(True, "M981 S1 P20000", "enable"), (False, "M981 S0 P20000", "disable")]
)
def test_camera_switches_request_a_fresh_status(client, enable, gcode, control):
    client.set_timelapse(enable)
    client.set_liveview(enable)
    timelapse, push1, live, push2 = sent(client)
    assert timelapse["print"]["param"] == gcode
    assert live["xcam"]["control"] == control
    assert push1["pushing"]["command"] == push2["pushing"]["command"] == "pushall"
