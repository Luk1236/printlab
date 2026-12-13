"""The step history behind the printer card: what ran since the print started, and for how long."""

from types import SimpleNamespace

import pytest

from backend.app.services import print_steps

PRINTER = 987


@pytest.fixture(autouse=True)
def clean():
    print_steps.forget(PRINTER)
    yield
    print_steps.forget(PRINTER)


def state(stage=-1, gcode_state="RUNNING", name="Vase", connected=True):
    return SimpleNamespace(
        stg_cur=stage, state=gcode_state, subtask_name=name, gcode_file="vase.gcode.3mf", connected=connected
    )


def test_a_print_is_recorded_step_by_step():
    print_steps.record(PRINTER, state(2), "Heatbed preheating", now=100)
    print_steps.record(PRINTER, state(2), "Heatbed preheating", now=150)
    print_steps.record(PRINTER, state(1), "Auto bed leveling", now=220)
    print_steps.record(PRINTER, state(0), "Printing", now=400)

    snap = print_steps.snapshot(PRINTER)
    assert snap["name"] == "Vase"
    assert snap["started_at"] == 100
    assert snap["current"] == {"step": "0", "started_at": 400}
    assert [(s["step"], s["seconds"]) for s in snap["steps"]] == [("2", 120), ("1", 180)]
    assert print_steps.current_since(PRINTER) == 400


def test_repeated_steps_add_up_even_after_the_list_is_full():
    now = 0
    for _ in range(print_steps.MAX_STEPS):
        print_steps.record(PRINTER, state(4), "Changing filament", now=now)
        print_steps.record(PRINTER, state(0), "Printing", now=now + 30)
        now += 100
    snap = print_steps.snapshot(PRINTER)
    assert len(snap["steps"]) == print_steps.MAX_STEPS
    assert {"step": "4", "count": print_steps.MAX_STEPS, "seconds": print_steps.MAX_STEPS * 30} in snap["totals"]


def test_the_history_stays_after_the_print_and_restarts_with_the_next():
    print_steps.record(PRINTER, state(0), "Printing", now=10)
    print_steps.record(PRINTER, state(0, "FINISH"), None, now=60)
    print_steps.record(PRINTER, state(0, "IDLE"), None, now=90)
    snap = print_steps.snapshot(PRINTER)
    assert (snap["ended_at"], snap["current"]) == (60, None)
    assert snap["steps"] == [{"step": "0", "started_at": 10, "seconds": 50}]

    print_steps.record(PRINTER, state(2, name="Box"), "Heatbed preheating", now=200)
    snap = print_steps.snapshot(PRINTER)
    assert (snap["name"], snap["started_at"], snap["steps"]) == ("Box", 200, [])


def test_a_second_print_right_after_the_first_starts_its_own_history():
    print_steps.record(PRINTER, state(0), "Printing", now=10)
    print_steps.record(PRINTER, state(2, name="Box"), "Heatbed preheating", now=20)
    assert print_steps.snapshot(PRINTER)["started_at"] == 20


def test_a_lost_connection_does_not_end_the_step():
    print_steps.record(PRINTER, state(0), "Printing", now=10)
    print_steps.record(PRINTER, state(0, "IDLE", connected=False), None, now=20)
    print_steps.record(PRINTER, state(0), "Printing", now=500)
    snap = print_steps.snapshot(PRINTER)
    assert snap["current"] == {"step": "0", "started_at": 10}


@pytest.mark.parametrize(
    ("given", "derived", "expected"),
    [
        (state(0, "PAUSE"), "Printing", "paused"),  # stage 0 stays up while paused
        (state(6, "PAUSE"), "Paused (filament ran out)", "6"),
        (state(255), "Heating heatbed", "heating_bed"),
        (state(-1), "Heating nozzle", "heating_nozzle"),
        (state(-1), None, "0"),
        (state(-1, "PREPARE"), None, "preparing"),
        (state(90), "Preparing", "preparing"),
        (state(0, "IDLE"), None, None),
    ],
)
def test_step_names(given, derived, expected):
    assert print_steps.step_key(given, derived) == expected


def test_nothing_recorded_yet():
    assert print_steps.snapshot(PRINTER)["steps"] == []
    assert print_steps.current_since(PRINTER) is None
    assert print_steps.current_step(PRINTER) is None
