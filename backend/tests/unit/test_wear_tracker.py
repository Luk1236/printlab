"""Tests für den Verschleißteil- und Predictive-Maintenance-Tracker."""

from backend.app.services import wear_tracker


class TestWearTracker:
    def test_record_standard_print_usage(self, tmp_path, monkeypatch):
        test_file = tmp_path / "wear_test.json"
        monkeypatch.setattr(wear_tracker, "WEAR_FILE", test_file)

        overview = wear_tracker.record_print_usage(
            printer_id="p2s_test",
            print_time_hours=10.0,
            filament_type="PLA",
        )
        assert overview["printer_id"] == "p2s_test"
        assert overview["overall_status"] in ("OK", "WARN", "CRITICAL")

        nozzle = next(c for c in overview["components"] if c["id"] == "nozzle")
        assert nozzle["used_hours"] == 10.0
        assert nozzle["remaining_hours"] > 0
        assert nozzle["health_percent"] > 90.0

    def test_record_abrasive_print_usage_accelerates_wear(self, tmp_path, monkeypatch):
        test_file = tmp_path / "wear_test.json"
        monkeypatch.setattr(wear_tracker, "WEAR_FILE", test_file)

        # 5 Stunden PLA-CF mit Abrasiv-Faktor (5x Multiplikator)
        overview = wear_tracker.record_print_usage(
            printer_id="p2s_abrasive",
            print_time_hours=5.0,
            filament_type="PLA-CF",
        )
        nozzle = next(c for c in overview["components"] if c["id"] == "nozzle")
        assert nozzle["used_hours"] == 25.0  # 5h * 5x = 25h

    def test_reset_wear_component(self, tmp_path, monkeypatch):
        test_file = tmp_path / "wear_test.json"
        monkeypatch.setattr(wear_tracker, "WEAR_FILE", test_file)

        wear_tracker.record_print_usage("p2s_reset", 20.0, "PLA")
        ok = wear_tracker.reset_wear_component("p2s_reset", "nozzle")
        assert ok is True

        cur = wear_tracker.get_printer_wear("p2s_reset")
        assert cur["nozzle_hours"] == 0.0

    def test_glass_fiber_multipliers_and_material_weighted_build_plate(self, tmp_path, monkeypatch):
        test_file = tmp_path / "wear_test.json"
        monkeypatch.setattr(wear_tracker, "WEAR_FILE", test_file)

        # PLA-GF beschleunigt Düsenverschleiß um 5x; PLA gewichtet Druckbett-Reinigung 1.0x
        wear_tracker.record_print_usage("p2s_plate", 4.0, "PLA-GF")
        after_gf = wear_tracker.get_printer_wear("p2s_plate")
        assert after_gf["nozzle_hours"] == 20.0
        assert after_gf["build_plate_clean_hours"] == 4.0

        # ABS gewichtet Druckbett-Reinigung 1.5x (10h * 1.5 = +15h -> 19h gesamt)
        overview = wear_tracker.record_print_usage("p2s_plate", 10.0, "ABS")
        plate = next(c for c in overview["components"] if c["id"] == "build_plate_clean")
        assert plate["used_hours"] == 19.0
        assert plate["max_hours"] == 30.0

        assert wear_tracker.reset_wear_component("p2s_plate", "build_plate_clean") is True
        assert wear_tracker.get_printer_wear("p2s_plate")["build_plate_clean_hours"] == 0.0
