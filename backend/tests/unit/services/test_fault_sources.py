"""Störungen aus ``hms`` und ``print_error`` dürfen sich nicht gegenseitig verdrängen."""

import json
from unittest.mock import MagicMock

import pytest

from backend.app.services.bambu_mqtt import BambuMQTTClient

WRONG_PRINTER = 0x05004037
PLATE = 0x05008051
FIRMWARE = {"attr": 0x05000300, "code": 0x0002000E}


@pytest.fixture
def client():
    c = BambuMQTTClient(ip_address="192.0.2.1", serial_number="22E-TEST", access_code="12345678")
    c._client = MagicMock()
    c.state.connected = True
    return c


def codes(client):
    return [e.full_code for e in client.state.hms_errors]


def push(client, **fields):
    client._process_message({"print": {"command": "push_status", **fields}})


def test_an_hms_only_message_keeps_the_print_error(client):
    push(client, print_error=WRONG_PRINTER)
    push(client, hms=[])
    assert codes(client) == ["05004037"]
    push(client, hms=[FIRMWARE])
    assert codes(client) == ["050003000002000E", "05004037"]


def test_a_cleared_print_error_goes_away_without_an_hms_list(client):
    push(client, print_error=PLATE)
    push(client, print_error=0)
    assert codes(client) == []


def test_a_new_print_error_replaces_the_old_one(client):
    push(client, print_error=PLATE)
    push(client, print_error=WRONG_PRINTER)
    assert codes(client) == ["05004037"]


def test_a_message_without_faults_changes_nothing(client):
    push(client, hms=[FIRMWARE], print_error=PLATE)
    push(client, mc_percent=3)
    assert codes(client) == ["050003000002000E", "05008051"]


def test_clearing_also_closes_the_dialog_on_the_printer(client):
    push(client, hms=[FIRMWARE], print_error=PLATE)
    client._client.publish.reset_mock()
    client.clear_hms_errors()
    sent = [json.loads(call.args[1]) for call in client._client.publish.call_args_list]
    assert sent[0]["print"]["command"] == "clean_print_error"
    assert [(m["system"]["command"], m["system"]["action"], m["system"]["err"]) for m in sent[1:]] == [
        ("uiop", "close", "05008051")
    ]
    push(client, mc_percent=4)
    assert codes(client) == []
