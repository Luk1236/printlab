"""Störungen vorab freigeben: was PrintLab von selbst übergeht und was nie."""

import asyncio
from types import SimpleNamespace

import pytest

from backend.app.api.routes import fault_auto_ignore_route
from backend.app.services import fault_auto_ignore as module
from backend.app.services.bambu_mqtt_types import HMSError
from backend.app.services.fault_auto_ignore import GROUPS, MAX_ATTEMPTS, FaultAutoIgnore
from backend.app.services.hms_errors import describe_fault

PLATE = "05008051"


def fault(code, severity=2, actions=()):
    return HMSError(code="0x1", attr=0, module=5, severity=severity, actions=list(actions), job_id="7", full_code=code)


class Client:
    def __init__(self, state, clears_after=1):
        self.state = state
        self.sent = []
        self.refreshed = 0
        self.clears_after = clears_after

    def execute_hms_action(self, code, action, job_id):
        self.sent.append((code, action, job_id))
        if len(self.sent) >= self.clears_after:
            self.state.state = "RUNNING"
            self.state.hms_errors = []
        return True

    def request_status_update(self):
        self.refreshed += 1
        return True


@pytest.fixture
def setup(tmp_path, monkeypatch):
    service = FaultAutoIgnore(tmp_path / "fault_auto_ignore.json")
    state = SimpleNamespace(state="PAUSE", connected=True, subtask_id="7", gcode_file="a.3mf", hms_errors=[])
    client = Client(state)
    monkeypatch.setattr(module.printer_manager, "get_status", lambda _id: state)
    monkeypatch.setattr(module.printer_manager, "get_client", lambda _id: client)
    monkeypatch.setattr(module, "RETRY_SECONDS", 0)
    return service, state, client


async def settle():
    for _ in range(20):
        await asyncio.sleep(0)


async def test_nothing_is_released_by_default(setup):
    service, state, client = setup
    state.hms_errors = [fault(PLATE, actions=["IGNORE_RESUME"])]
    service.note_status(1, state)
    await settle()
    assert client.sent == []
    assert service.suppressed(1, state) == set()


async def test_released_plate_fault_is_ignored_and_remembered(setup):
    service, state, client = setup
    service.configure(1, ["plate_type"])
    state.hms_errors = [fault(PLATE, actions=["PROBLEM_SOLVED_RESUME", "IGNORE_RESUME", "STOP_PRINTING"])]
    assert service.suppressed(1, state) == {PLATE}
    service.note_status(1, state)
    await settle()
    assert client.sent == [(PLATE, "IGNORE_RESUME", "7")]
    assert [entry["code"] for entry in service.status(1)["history"]] == [PLATE]


async def test_fault_without_button_resumes(setup):
    service, state, client = setup
    service.configure(1, ["plate_type"])
    state.hms_errors = [fault("03008011")]
    service.note_status(1, state)
    await settle()
    assert client.sent[0][1] == "RESUME_PRINTING"


async def test_second_severe_fault_blocks(setup):
    service, state, client = setup
    service.configure(1, ["plate_type"])
    state.hms_errors = [fault(PLATE), fault("0300010000010001", severity=1)]
    service.note_status(1, state)
    await settle()
    assert client.sent == []
    assert service.suppressed(1, state) == set()


async def test_companion_notice_does_not_block(setup):
    service, state, client = setup
    service.configure(1, ["plate_marker"])
    state.hms_errors = [fault("05008062", actions=["IGNORE_RESUME"]), fault("0C0003000002000C")]
    assert service.suppressed(1, state) == {"05008062", "0C0003000002000C"}
    service.note_status(1, state)
    await settle()
    assert len(client.sent) == 1


async def test_gives_up_and_shows_the_fault(setup):
    service, state, client = setup
    client.clears_after = 99
    service.configure(1, ["plate_type"])
    state.hms_errors = [fault(PLATE)]
    service.note_status(1, state)
    await settle()
    assert len(client.sent) == MAX_ATTEMPTS
    assert client.refreshed == 1
    assert service.suppressed(1, state) == set()
    service.note_status(1, state)
    await settle()
    assert len(client.sent) == MAX_ATTEMPTS
    # Beim nächsten Druck wieder von vorn.
    state.subtask_id = "8"
    client.clears_after = 0
    service.note_status(1, state)
    await settle()
    assert len(client.sent) == MAX_ATTEMPTS + 1


async def test_later_pause_with_an_old_fault_is_left_alone(setup, monkeypatch):
    """Hält jemand den Druck selbst an, während die alte Meldung noch dasteht, darf PrintLab nicht weiterdrucken."""
    service, state, client = setup
    now = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    service.configure(1, ["camera"])
    state.state, state.hms_errors = "RUNNING", [fault("05008072")]
    service.note_status(1, state)
    now[0] += module.STALE_SECONDS + 1
    state.state = "PAUSE"
    service.note_status(1, state)
    await settle()
    assert client.sent == []


async def test_running_printer_is_not_touched_and_fault_appears_after_grace(setup, monkeypatch):
    service, state, client = setup
    now = [100.0]
    monkeypatch.setattr(module.time, "monotonic", lambda: now[0])
    service.configure(1, ["plate_type"])
    state.state, state.hms_errors = "PREPARE", [fault(PLATE)]
    service.note_status(1, state)
    assert service.suppressed(1, state) == {PLATE}
    now[0] += module.PAUSE_GRACE_SECONDS
    assert service.suppressed(1, state) == set()
    assert client.sent == []


def test_settings_survive_a_restart(setup, tmp_path):
    service, _, _ = setup
    service.configure(1, ["camera", "unbekannt"])
    again = FaultAutoIgnore(service.path)
    assert again.enabled(1) == ["camera"]
    assert again.enabled(2) == []


def test_groups_hold_only_documented_pausing_faults():
    for group in GROUPS.values():
        for code in group.codes | group.companions:
            assert describe_fault(code, "22E"), code
        assert all(len(code) == 8 for code in group.codes)
        assert all(len(code) == 16 for code in group.companions)


def test_route_accepts_every_group():
    assert set(fault_auto_ignore_route.GroupKey.__args__) == set(GROUPS)


@pytest.mark.parametrize(
    "word", ["temperature", "heating", "fire", "collide", "foreign object detected", "clump", "door is open"]
)
def test_dangerous_faults_cannot_be_released(word):
    for group in GROUPS.values():
        for code in group.codes:
            assert word not in (describe_fault(code, "22E") or "").lower(), code
