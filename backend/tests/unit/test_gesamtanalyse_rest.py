"""Reste der Gesamtanalyse: Not-Halt-Kette, GPIO-Auswerfer, HX711, Shop-Aufträge, Auftragsverfolgung, Farm-Verbund."""

from __future__ import annotations

import asyncio
import itertools
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from backend.app.models.library import LibraryFile
from backend.app.models.print_queue import PrintQueueItem
from backend.app.models.settings import Settings
from backend.app.models.spool import Spool
from backend.app.models.spool_assignment import SpoolAssignment
from backend.app.services import (
    auto_ejector,
    customer_tracking,
    ecommerce_bridge,
    ecommerce_fulfillment,
    farm_mesh_relay,
    finished_goods,
    fork_startup,
    gpio_hardware,
    spool_scale_hx711 as scale,
)
from backend.app.services.gpio_hardware import GpioHardwareService


class FakeGpio:
    """Verhält sich wie RPi.GPIO: Lesen und Schalten nur nach ``setup``."""

    BCM, IN, OUT, LOW, HIGH, PUD_UP, PUD_DOWN = "BCM", "IN", "OUT", 0, 1, "UP", "DOWN"

    def __init__(self, levels: dict[int, int] | None = None):
        self.levels = levels or {}
        self.modes: dict[int, tuple] = {}
        self.writes: list[tuple[int, int]] = []
        self.duty: list[float] = []

    def setmode(self, _mode):
        pass

    def setwarnings(self, _flag):
        pass

    def setup(self, pin, mode, pull_up_down=None, initial=None):
        self.modes[pin] = (mode, pull_up_down)

    def input(self, pin):
        if self.modes.get(pin, (None,))[0] != self.IN:
            raise RuntimeError("You must setup() the GPIO channel first")
        return self.levels.get(pin, 1)

    def output(self, pin, value):
        if self.modes.get(pin, (None,))[0] != self.OUT:
            raise RuntimeError("The GPIO channel has not been set up as an OUTPUT")
        self.writes.append((pin, value))

    def PWM(self, _pin, _freq):  # noqa: N802 — Name aus RPi.GPIO
        return SimpleNamespace(
            start=self.duty.append, ChangeDutyCycle=self.duty.append, stop=lambda: self.duty.append(0)
        )


def _service(tmp_path, gpio: FakeGpio, **cfg) -> GpioHardwareService:
    service = GpioHardwareService(config_path=tmp_path / "gpio.json")
    service.config.update(enabled=True, **cfg)
    service._gpio, service._is_simulated = gpio, False
    return service


@pytest.fixture
def quiet_estop(monkeypatch):
    """Not-Halt ohne Nebenwirkungen auf Magazin und Protokoll; liefert die Protokolleinträge."""
    entries: list[dict] = []
    monkeypatch.setattr(gpio_hardware, "get_hardware", lambda _id: SimpleNamespace(emergency_stop=lambda: None))
    monkeypatch.setattr(gpio_hardware.audit_log, "record", lambda **kw: entries.append(kw))
    return entries


# ---------------------------------------------------------------- Not-Halt


def _fake_printers(monkeypatch, states: dict[int, tuple[str, bool]], refuse: tuple[int, ...] = ()):
    """Ersetzt nur die Daten des echten PrinterManager, damit ein falscher Methodenname auffällt."""
    stopped: list[int] = []

    def client(pid, state, connected):
        def stop():
            if pid in refuse:
                raise OSError("Verbindung weg")
            stopped.append(pid)
            return True

        return SimpleNamespace(
            state=SimpleNamespace(state=state, connected=connected), check_staleness=lambda: connected, stop_print=stop
        )

    monkeypatch.setattr(
        gpio_hardware.printer_manager, "_clients", {pid: client(pid, *value) for pid, value in states.items()}
    )
    return stopped


def test_estop_stops_every_running_printer(tmp_path, monkeypatch, quiet_estop):
    states = {1: ("RUNNING", True), 2: ("IDLE", True), 3: ("PREPARE", True), 4: ("RUNNING", False)}
    stopped = _fake_printers(monkeypatch, states)
    GpioHardwareService(config_path=tmp_path / "gpio.json").trigger_emergency_stop()
    assert stopped == [1, 3]
    assert quiet_estop[0]["ok"] is True


def test_estop_goes_on_when_one_printer_fails_and_records_it(tmp_path, monkeypatch, quiet_estop):
    stopped = _fake_printers(monkeypatch, {1: ("RUNNING", True), 2: ("RUNNING", True)}, refuse=(1,))
    GpioHardwareService(config_path=tmp_path / "gpio.json").trigger_emergency_stop()
    assert stopped == [2]
    assert quiet_estop[0]["ok"] is False
    assert quiet_estop[0]["details"]["failed_printers"] == [1]


def test_estop_button_is_read_by_the_monitor(tmp_path, monkeypatch, quiet_estop):
    _fake_printers(monkeypatch, {})
    gpio = FakeGpio({26: 1})
    service = _service(tmp_path, gpio)
    assert service._setup_pins()
    assert gpio.modes[26] == (gpio.IN, gpio.PUD_DOWN)
    service.start()
    try:
        assert service.get_status()["monitoring"] is True
        assert not service.is_estop_active()
        gpio.levels[26] = 0  # Öffner gedrückt oder Kabel gebrochen
        for _ in range(100):
            if service.is_estop_active():
                break
            gpio_hardware.time.sleep(0.02)
        assert service.is_estop_active()
    finally:
        service.stop()


def test_a_broken_monitor_is_reported(tmp_path, caplog):
    gpio = FakeGpio()
    gpio.setup = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("belegt"))
    service = _service(tmp_path, gpio)
    assert service._setup_pins() is False
    assert "belegt" in service.get_status()["monitor_error"]
    assert service.get_status()["monitoring"] is False
    assert "Not-Halt-Taster wirkt nicht" in caplog.text


def test_pause_button_uses_the_printer_client(tmp_path, monkeypatch, quiet_estop):
    calls: list[str] = []
    state = SimpleNamespace(state="RUNNING", connected=True)
    client = SimpleNamespace(state=state, pause_print=lambda: calls.append("pause"), resume_print=lambda: None)
    monkeypatch.setattr(gpio_hardware.printer_manager, "_clients", {1: client})
    service = _service(tmp_path, FakeGpio({26: 1, 16: 1, 20: 0}), debounce_ms=10_000)
    service._setup_pins()
    service._last_edge_time.clear()
    service.start()
    try:
        for _ in range(100):
            if calls:
                break
            gpio_hardware.time.sleep(0.02)
    finally:
        service.stop()
    assert calls == ["pause"]


@pytest.mark.asyncio
async def test_monitor_starts_with_the_app(tmp_path, monkeypatch):
    started: list[bool] = []
    monkeypatch.setattr(gpio_hardware.gpio_service, "start_if_enabled", lambda: started.append(True))
    monkeypatch.setenv("PRINTLAB_DISABLE_BUILTIN_SLICER", "1")
    monkeypatch.setenv("PRINTLAB_DISABLE_ASSISTANT_AUTOSETUP", "1")
    monkeypatch.setenv("HOST", "127.0.0.1")
    await fork_startup.on_startup(tmp_path, lambda: None)
    assert started == [True]


# ---------------------------------------------------------------- Auswerfer


def test_pneumatic_ejector_pulses_and_switches_off(tmp_path):
    gpio = FakeGpio()
    ok, _ = _service(tmp_path, gpio).drive_ejector("gpio_pneumatic", 12, 0.05)
    assert ok
    assert gpio.writes == [(12, 1), (12, 0)]


def test_servo_ejector_strokes_and_returns(tmp_path):
    gpio = FakeGpio()
    ok, _ = _service(tmp_path, gpio).drive_ejector("gpio_servo", 12, 0.05)
    assert ok
    assert gpio.duty == [2.5, 7.5, 2.5, 0]


def test_estop_aborts_the_stroke_and_switches_off(tmp_path):
    gpio = FakeGpio()
    service = _service(tmp_path, gpio)
    service._estop_triggered = True
    ok, reason = service.drive_ejector("gpio_pneumatic", 12, 5.0)
    assert not ok and "Not-Halt" in reason
    assert gpio.writes[-1] == (12, 0)


def test_ejector_refuses_occupied_pins(tmp_path, monkeypatch):
    service = _service(tmp_path, FakeGpio())
    assert not service.drive_ejector("gpio_pneumatic", 26, 0.1)[0]  # Not-Halt
    monkeypatch.setattr(gpio_hardware, "DATA_DIR", tmp_path)
    (tmp_path / "gpio_mechanik.json").write_text("{}", encoding="utf-8")
    ok, reason = service.drive_ejector("gpio_servo", 18, 0.1)
    assert not ok and "door_servo" in reason
    assert service._gpio.writes == []


def test_gpio_ejection_reports_what_the_hardware_did(monkeypatch):
    monkeypatch.setattr(auto_ejector, "_config", {**auto_ejector._config, "enabled": True})
    monkeypatch.setattr(auto_ejector, "_estop_active", lambda: False)
    state = SimpleNamespace(connected=True, state="FINISH", temperatures={"bed_temp": 25.0})
    monkeypatch.setattr(
        "backend.app.services.printer_manager.printer_manager",
        SimpleNamespace(get_client=lambda _p: object(), get_status=lambda _p: state),
    )
    monkeypatch.setattr(gpio_hardware.gpio_service, "drive_ejector", lambda *a: (True, "Auswerfer hat ausgelöst."))
    done = auto_ejector.execute_part_ejection(1, mode_override="gpio_pneumatic")
    assert done["success"] and done["gpio_triggered"]

    calls: list[tuple] = []
    monkeypatch.setattr(gpio_hardware.gpio_service, "drive_ejector", lambda *a: calls.append(a) or (True, ""))
    state.state = "RUNNING"
    assert not auto_ejector.execute_part_ejection(1, mode_override="gpio_pneumatic")["success"]
    assert calls == []


# ---------------------------------------------------------------- HX711


class FakeHx711(FakeGpio):
    """Schiebt bei jedem Takt ein Bit des nächsten Werts heraus."""

    def __init__(self, values, dt=5, sck=6):
        super().__init__()
        self.values, self.dt, self.sck, self.bit = itertools.cycle(values), dt, sck, -1
        self.current = 0

    def input(self, pin):
        super().input(pin)
        if self.bit < 0:
            return 0  # bereit
        return (self.current >> (23 - self.bit)) & 1

    def output(self, pin, value):
        super().output(pin, value)
        if value:
            self.bit += 1
            if self.bit == 0:
                self.current = next(self.values) & 0xFFFFFF
            elif self.bit == 24:
                self.bit = -1


@pytest.fixture
def real_scale(tmp_path, monkeypatch):
    monkeypatch.setattr(scale, "STATE_FILE", tmp_path / "hx711.json")
    monkeypatch.setattr(scale, "DATA_DIR", tmp_path)
    monkeypatch.setattr(scale, "_state", {**scale._state, "hardware_enabled": True})
    monkeypatch.setattr(scale, "MAX_SCK_HIGH_S", 1.0)  # die Attrappe hat keine Zeitvorgabe

    def use(values):
        monkeypatch.setattr(gpio_hardware.gpio_service, "_gpio", FakeHx711(values))
        monkeypatch.setattr(gpio_hardware.gpio_service, "_is_simulated", False)

    return use


@pytest.mark.parametrize("value", [0, 1, 123_456, -1, -98_765, 0x7FFFFE, -0x7FFFFF])
def test_hx711_decodes_signed_values(real_scale, value):
    real_scale([value])
    assert scale.read_raw_counts() == value


def test_scale_tares_calibrates_and_weighs(real_scale):
    real_scale([10_000])
    scale.tare_scale()
    real_scale([10_000 + 500 * 420])
    assert scale.calibrate_scale(500.0)["calibration_factor"] == 420.0
    real_scale([10_000 + 980 * 420])
    result = scale.read_spool_net_weight("bambu_reusable")
    assert (result["gross_weight_grams"], result["net_filament_grams"]) == (980.0, 750.0)
    assert scale.verify_job_filament_preflight(700.0)["can_safely_print"] is True
    assert scale.verify_job_filament_preflight(745.0)["can_safely_print"] is False


def test_a_single_outlier_does_not_move_the_weight(real_scale):
    real_scale([1000, 1001, 8_000_000, 999, 1000, 1002, 1000])
    assert scale.read_raw_counts() == 1000


def test_scale_never_invents_a_value(real_scale, monkeypatch):
    real_scale([0x7FFFFF])  # übersteuert
    with pytest.raises(scale.ScaleError):
        scale.read_raw_counts()
    monkeypatch.setattr(gpio_hardware.gpio_service, "_gpio", None)
    with pytest.raises(scale.ScaleError):
        scale.read_spool_net_weight()


def test_calibrating_an_empty_scale_is_refused(real_scale):
    real_scale([10_000])
    scale.tare_scale()
    with pytest.raises(ValueError, match="Gewicht auflegen"):
        scale.calibrate_scale(500.0)


@pytest.mark.asyncio
async def test_scale_routes_with_real_hardware(async_client, real_scale, monkeypatch):
    real_scale([42_000 + 980 * 420])
    scale._state.update(tare_offset=42_000.0, calibration_factor=420.0)
    ok = await async_client.post("/api/v1/hardware/scale/read-spool", json={"spool_type": "bambu_reusable"})
    assert ok.status_code == 200
    assert ok.json()["simulated"] is False and ok.json()["net_filament_grams"] == 750.0

    monkeypatch.setattr(gpio_hardware.gpio_service, "_gpio", None)
    assert (await async_client.post("/api/v1/hardware/scale/tare")).status_code == 503
    same = await async_client.put("/api/v1/hardware/scale/hardware", json={"enabled": True, "dt_pin": 5, "sck_pin": 5})
    assert same.status_code == 400


# ---------------------------------------------------------------- Handscanner


@pytest.mark.asyncio
async def test_scanner_assigns_a_real_spool(async_client, db_session, printer_factory):
    printer = await printer_factory()
    spool = Spool(material="PETG", brand="Test", label_weight=1000, weight_used=100)
    db_session.add(spool)
    await db_session.commit()

    scan = await async_client.post("/api/v1/hardware/scanner/scan", json={"raw_barcode": f"SPOOL-{spool.id}"})
    assert scan.json()["found"] is True and scan.json()["simulated"] is False

    body = {"spool_id": str(spool.id), "printer_id": str(printer.id), "tray_slot": 6}
    done = await async_client.post("/api/v1/hardware/scanner/assign-spool-to-slot", json=body)
    assert done.status_code == 200
    row = (await db_session.execute(select(SpoolAssignment))).scalar_one()
    assert (row.spool_id, row.ams_id, row.tray_id) == (spool.id, 1, 2)

    missing = {**body, "spool_id": "99999"}
    assert (await async_client.post("/api/v1/hardware/scanner/assign-spool-to-slot", json=missing)).status_code == 400


# ---------------------------------------------------------------- Shop-Aufträge


@pytest.fixture
def shop(tmp_path, monkeypatch):
    monkeypatch.setattr(finished_goods, "_STORAGE_FILE", tmp_path / "finished_goods.json")
    monkeypatch.setattr(ecommerce_fulfillment, "_ORDERS_FILE", tmp_path / "orders.json")
    monkeypatch.setattr(customer_tracking, "_tracking_secret", "test-secret")


async def _article(db, tmp_path, stock=1) -> LibraryFile:
    lib = LibraryFile(filename="teil.3mf", file_path=str(tmp_path / "teil.3mf"), file_type="3mf", file_size=1)
    db.add(lib)
    await db.commit()
    finished_goods.upsert_item(
        {
            "sku": "TEIL",
            "name": "Teil",
            "quantity_on_hand": stock,
            "library_file_id": lib.id,
            "filament_material": "PETG",
        }
    )
    return lib


def _order(number="77", quantity=3) -> dict:
    return ecommerce_bridge.process_shopify_order(
        {
            "id": number,
            "order_number": number,
            "customer": {"first_name": "Erika", "last_name": "Muster", "email": "erika@example.de"},
            "line_items": [{"id": 1, "sku": "TEIL", "title": "Teil", "quantity": quantity}],
        }
    )


async def _queue_count(db) -> int:
    return len((await db.execute(select(PrintQueueItem))).scalars().all())


@pytest.mark.asyncio
async def test_a_repeated_order_is_neither_printed_nor_reserved_twice(db_session, tmp_path, shop):
    await _article(db_session, tmp_path)
    first = await ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session)
    again = await ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session)
    assert again["duplicate"] is True
    assert again["queued_item_ids"] == first["queued_item_ids"]
    assert await _queue_count(db_session) == 2
    assert len(ecommerce_fulfillment.list_orders()) == 1


@pytest.mark.asyncio
async def test_simultaneous_deliveries_count_once(db_session, tmp_path, shop):
    await _article(db_session, tmp_path)
    results = await asyncio.gather(
        *(ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session) for _ in range(4))
    )
    assert sum(1 for r in results if r.get("duplicate")) == 3
    assert await _queue_count(db_session) == 2


@pytest.mark.asyncio
async def test_a_repeat_after_shipping_keeps_the_tracking(db_session, tmp_path, shop):
    await _article(db_session, tmp_path)
    order = await ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session)
    await ecommerce_fulfillment.mark_order_shipped(order["order_id"], "T-1")
    await ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session)
    assert ecommerce_fulfillment.get_order(order["order_id"])["order_status"] == "shipped"


def test_orders_without_a_number_are_told_apart():
    one = ecommerce_bridge.process_shopify_order({"line_items": [{"sku": "A", "quantity": 1}]})
    two = ecommerce_bridge.process_shopify_order({"line_items": [{"sku": "B", "quantity": 1}]})
    assert ecommerce_fulfillment.resolve_order_id(one) != ecommerce_fulfillment.resolve_order_id(two)
    assert ecommerce_fulfillment.resolve_order_id(one) == ecommerce_fulfillment.resolve_order_id(dict(one))


@pytest.mark.asyncio
async def test_sap_orders_reach_the_queue(async_client, db_session, tmp_path, shop, monkeypatch):
    await _article(db_session, tmp_path, stock=0)
    monkeypatch.setitem(ecommerce_bridge._config, "sap_erp_api_token", "sap-token-123456")
    body = {"sap_sales_order_id": "4711", "materials": [{"material_id": "TEIL", "quantity": 2}]}
    headers = {"Authorization": "Bearer sap-token-123456"}
    resp = await async_client.post("/api/v1/integrations/ecommerce/sap-erp/order", json=body, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["simulated"] is False and len(resp.json()["queued_item_ids"]) == 2


@pytest.mark.asyncio
async def test_an_order_arriving_during_the_shop_callback_survives(db_session, tmp_path, shop):
    await _article(db_session, tmp_path)
    order = await ecommerce_fulfillment.fulfill_order_end_to_end(_order("1"), db=db_session)
    await ecommerce_fulfillment.mark_order_shipped(order["order_id"], "T-1")

    async def shop_answers(_request):
        await ecommerce_fulfillment.fulfill_order_end_to_end(_order("2"), db=db_session)
        return httpx.Response(200)

    result = await ecommerce_fulfillment.push_tracking_to_shop(
        order["order_id"], shop_url="https://shop.example.com/t", transport=httpx.MockTransport(shop_answers)
    )
    assert result["synced"] is True
    assert len(ecommerce_fulfillment.list_orders()) == 2


# ---------------------------------------------------------------- Auftragsverfolgung


@pytest.mark.asyncio
async def test_tracking_follows_the_real_order(async_client, db_session, tmp_path, shop, monkeypatch):
    await _article(db_session, tmp_path)
    order = await ecommerce_fulfillment.fulfill_order_end_to_end(_order(), db=db_session)
    oid = order["order_id"]
    token = (await async_client.post("/api/v1/portal/tracking/token", json={"order_id": oid})).json()["tracking_token"]
    url = f"/api/v1/portal/tracking/{token}"

    data = (await async_client.get(url)).json()
    assert (data["order_status"], data["progress_percent"], data["printer_name"]) == ("QUEUED", 0.0, None)
    assert data["estimated_completion"] is None
    assert "Erika" not in str(data) and "example.de" not in str(data)

    first, second = order["queued_item_ids"]
    item = await db_session.get(PrintQueueItem, first)
    item.status, item.printer_id = "printing", None
    await db_session.commit()
    assert (await async_client.get(url)).json()["order_status"] == "PRINTING"

    await ecommerce_fulfillment.on_queue_item_completed(first)
    assert (await async_client.get(url)).json()["progress_percent"] == 50.0
    await ecommerce_fulfillment.on_queue_item_completed(second)
    assert (await async_client.get(url)).json()["order_status"] == "QUALITY_CHECK"
    await ecommerce_fulfillment.mark_order_shipped(oid, "0034-1")
    done = (await async_client.get(url)).json()
    assert (done["order_status"], done["tracking_number"]) == ("DISPATCHED", "0034-1")


@pytest.mark.asyncio
async def test_unknown_tokens_and_orders_are_not_invented(async_client, shop):
    assert (await async_client.get("/api/v1/portal/tracking/tr_" + "0" * 24)).status_code == 404
    assert (await async_client.get("/api/v1/portal/tracking/tr_größer")).status_code == 404
    resp = await async_client.post("/api/v1/portal/tracking/token", json={"order_id": "GIBT-ES-NICHT"})
    assert resp.status_code == 404


# ---------------------------------------------------------------- Farm-Verbund


@pytest.fixture
def mesh(tmp_path, monkeypatch):
    monkeypatch.setattr(farm_mesh_relay, "_mesh_nodes", {})
    monkeypatch.setattr(farm_mesh_relay, "_NODES_FILE", tmp_path / "farm_mesh.json")
    return tmp_path / "farm_mesh.json"


@pytest.mark.asyncio
async def test_peers_are_polled_and_the_shortest_queue_wins(mesh):
    for name in ("a", "b", "weg"):
        farm_mesh_relay.register_peer_node(
            name, f"Farm {name}", "Ort", f"http://{name}:8000/", auth_token=f"key-{name}"
        )
    seen: dict[str, str] = {}

    def answer(request: httpx.Request) -> httpx.Response:
        seen[request.url.host] = request.headers["X-API-Key"]
        if request.url.host == "weg":
            raise httpx.ConnectError("aus")
        assert request.url.path == "/api/v1/mesh/local-load"
        return httpx.Response(200, json={"printers_count": 4 if request.url.host == "a" else 1, "queue_depth": 4})

    await farm_mesh_relay.refresh_peers(httpx.MockTransport(answer))
    assert seen == {"a": "key-a", "b": "key-b", "weg": "key-weg"}
    overview = farm_mesh_relay.get_mesh_aggregated_overview({"printers_count": 2, "queue_depth": 1})
    assert (overview["total_cluster_printers"], overview["total_cluster_queue_jobs"]) == (7, 9)
    assert {n["node_id"]: n["status"] for n in overview["remote_nodes"]} == {
        "A": "ONLINE",
        "B": "ONLINE",
        "WEG": "OFFLINE",
    }
    route = farm_mesh_relay.route_job_across_mesh("Teil")
    assert route["target_node_id"] == "A" and route["transferred"] is False


@pytest.mark.asyncio
async def test_a_broken_peer_answer_is_offline(mesh):
    farm_mesh_relay.register_peer_node("x", "X", "Ort", "http://x:8000")
    await farm_mesh_relay.refresh_peers(httpx.MockTransport(lambda _r: httpx.Response(200, text="<html>")))
    assert farm_mesh_relay.list_peer_nodes()[0]["status"] == "OFFLINE"
    assert farm_mesh_relay.route_job_across_mesh("Teil")["routed_target"] == "LOCAL"


def test_nodes_survive_a_restart_with_an_encrypted_token(mesh):
    farm_mesh_relay.register_peer_node("x", "X", "Ort", "http://x:8000", auth_token="geheimes-token-42")
    assert "geheimes-token-42" not in mesh.read_text(encoding="utf-8")
    farm_mesh_relay._mesh_nodes.clear()
    farm_mesh_relay.load_nodes()
    assert farm_mesh_relay.get_node_auth_token("x") == "geheimes-token-42"


@pytest.mark.asyncio
async def test_local_load_counts_the_database(async_client, db_session, printer_factory):
    await printer_factory()
    db_session.add_all([PrintQueueItem(status="pending"), PrintQueueItem(status="completed")])
    await db_session.commit()
    assert (await async_client.get("/api/v1/mesh/local-load")).json() == {"printers_count": 1, "queue_depth": 1}


# ---------------------------------------------------------------- Webhook: Abbrechen


@pytest.mark.asyncio
@pytest.mark.parametrize("verb", ["stop", "cancel"])
@pytest.mark.parametrize(("accepted", "status"), [(True, 200), (False, 502)])
async def test_webhook_stop_and_cancel_reach_the_printer(async_client, monkeypatch, verb, accepted, status):
    from backend.app.api.routes import webhook
    from backend.app.main import app

    calls: list[int] = []
    client = SimpleNamespace(
        state=SimpleNamespace(connected=True, state="RUNNING"),
        check_staleness=lambda: True,
        stop_print=lambda: calls.append(1) or accepted,
    )
    monkeypatch.setattr(webhook.printer_manager, "_clients", {1: client})
    for name in ("_enforce_webhook_signature", "check_webhook_permission"):

        async def allow(*_a, **_k):
            return None

        monkeypatch.setattr(webhook, name, allow)
    monkeypatch.setattr(webhook, "_mark_key_used", lambda *_a: None)
    monkeypatch.setattr(webhook, "check_printer_access", lambda *_a: None)
    app.dependency_overrides[webhook._webhook_api_key] = lambda: SimpleNamespace(id=1)
    try:
        resp = await async_client.post(f"/api/v1/webhook/printer/1/{verb}")
    finally:
        app.dependency_overrides.pop(webhook._webhook_api_key, None)
    assert resp.status_code == status
    assert calls == [1]


@pytest.mark.asyncio
async def test_the_simulation_switch_still_marks_demo_data(async_client, db_session):
    db_session.add(Settings(key="scanner_stub_enabled", value="true"))
    await db_session.commit()
    resp = await async_client.post("/api/v1/hardware/scanner/scan", json={"raw_barcode": "SPOOL:502"})
    assert resp.json()["simulated"] is True
