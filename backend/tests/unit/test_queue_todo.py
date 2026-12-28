"""Die To-do-Liste nennt je Drucker, was zu tun ist, und welche Aufträge darauf warten."""

from backend.app.services.queue_todo import build_todo

PETG = {"type": "PETG", "color": "#000000"}


def _job(job_id: int, printers: list[int], *, manual=False, short=False, missing=None) -> dict:
    return {
        "id": job_id,
        "name": f"Job {job_id}",
        "printer_ids": printers,
        "manual_start": manual,
        "filament_short": short,
        "missing": missing or {},
    }


def _todo(jobs, **state) -> list[tuple]:
    entries = build_todo(jobs, {1: "P2S", 2: "X1C"}, **{"plate_clear": (), "no_card": (), "sensor": {}, **state})
    return [(e["kind"], e["printer_id"], [j["id"] for j in e["jobs"]]) for e in entries]


def test_nothing_to_do_is_an_empty_list():
    assert _todo([_job(1, [1])]) == []
    assert _todo([], plate_clear={1}, no_card={1}) == []


def test_a_plate_to_clear_lists_every_job_for_that_printer():
    assert _todo([_job(1, [1]), _job(2, [2]), _job(3, [1])], plate_clear={1}) == [("plate_clear", 1, [1, 3])]


def test_what_stops_the_printer_comes_before_filament_and_start():
    jobs = [_job(1, [1], manual=True), _job(2, [1], missing={1: [PETG]})]
    assert _todo(jobs, no_card={1}, sensor={1: "Door"}) == [
        ("no_sd_card", 1, [2]),
        ("sensor", 1, [2]),
        ("load_filament", 1, [2]),
        ("start", 1, [1]),
    ]


def test_jobs_waiting_for_the_same_filament_share_one_entry():
    jobs = [_job(1, [1], missing={1: [PETG]}), _job(2, [1], missing={1: [dict(PETG)]})]
    assert _todo(jobs) == [("load_filament", 1, [1, 2])]


def test_a_filament_one_possible_printer_has_is_nothing_to_do():
    assert _todo([_job(1, [1, 2], missing={1: [PETG]})]) == []
    assert _todo([_job(1, [1, 2], missing={1: [PETG], 2: [PETG]})]) == [
        ("load_filament", 1, [1]),
        ("load_filament", 2, [1]),
    ]


def test_a_job_stopped_for_too_little_filament_says_so():
    assert _todo([_job(1, [1], manual=True, short=True)]) == [("spool_short", 1, [1])]
