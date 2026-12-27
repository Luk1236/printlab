"""Bambu Lab MQTT communication service.

IMPORTANT: Always use qos=1 for all MQTT publish calls!
The printer ignores qos=0 messages when busy broadcasting status updates.
Using qos=1 ensures the printer acknowledges and processes our commands immediately.
This was discovered when K-profile requests with qos=0 took 20-30 seconds,
but with qos=1 they respond instantly.
"""

import asyncio
import json
import logging
import os
import ssl
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from backend.app.services import ams_refill
from backend.app.services.bambu_hms_dispatch import dispatch_hms_action
from backend.app.services.hms_actions import get_actions_for_error_code
from backend.app.services.hms_errors import alert_level_from_print_error, describe_fault
from backend.app.utils.ams_drying import ACTIVE_DRY_STATUSES, DRY_COUNTDOWN_STALL_SECONDS
from backend.app.utils.ams_humidity import ams_humidity_percent
from backend.app.utils.paho_teardown import retire_paho_client

logger = logging.getLogger(__name__)

# AMS module name prefixes used in get_version responses.
# The numeric suffix after '/' is the AMS unit ID as reported in push_status.
#   "ams/<id>"  – original AMS (X1C, X1E, P1S, …)
#   "n3f/<id>"  – AMS 2 Pro (H2D Pro and similar)
#   "n3s/<id>"  – AMS HT (H2D Pro and similar; IDs typically start at 128)
_AMS_MODULE_PREFIXES = ("ams/", "n3f/", "n3s/")

# gcode_state values that mean the printer is not idle and must not be handed a
# new start-print (#2598). The firmware rejects a project_file while busy with
# 0500_4004 "Device is busy and cannot start a new task", and on some models
# (A1 mini reported) that error cancels the RUNNING job. IDLE / FINISH / FAILED
# are valid start targets and are deliberately excluded. Mirrors
# printer_manager.ACTIVE_PRINT_STATES and print_scheduler._ACTIVE_PRINT_STATES.
from backend.app.services.mqtt.ams_report_mixin import (  # noqa: F401 — Namensraum bleibt hier
    _EARLY_DRY_END_MINUTES,
    BambuMqttAmsReportMixin,
)
from backend.app.services.mqtt.commands_mixin import _ACTIVE_PRINT_STATES, BambuMqttCommandsMixin
from backend.app.services.mqtt.job_commands_mixin import (  # noqa: F401 — Namensraum bleibt hier
    BambuMqttJobCommandsMixin,
)
from backend.app.services.mqtt.kprofile_mixin import (  # noqa: F401 — Namensraum bleibt hier
    BambuMqttKProfileMixin,
)
from backend.app.services.mqtt.status_report_mixin import (  # noqa: F401 — Namensraum bleibt hier
    _END_OF_PRINT_PROBE_CLOSING_STATES,
    _END_OF_PRINT_PROBE_FIELDS,
    _END_OF_PRINT_PROBE_MAX_FRAMES,
    BambuMqttStatusReportMixin,
)

# CONNACK reason codes that mean the printer actively refused our credentials,
# as opposed to being unreachable or busy. Bambu speaks MQTT 3.1.1, whose
# single-byte CONNACK return codes paho maps onto the v5 reason-code space:
# return code 4 ("bad user name or password") -> 134, and 5 ("not authorized")
# -> 135. Both mean the same thing in practice for a Bambu printer: the access
# code (or, on some firmware, the serial used as the username) is wrong.
_CONNACK_AUTH_REJECTED = frozenset({134, 135})

# Short, stable slugs recorded on the client and surfaced to the connection
# diagnostic as a `params.reason` variant. Deliberately not free text — the
# frontend picks a localized message key off these.
CONNECT_ERROR_AUTH_REJECTED = "auth_rejected"
CONNECT_ERROR_REFUSED = "refused"


from backend.app.services.bambu_mapping import (
    _FIXED_EXTRUDER_ID,
    _FIXED_NOZZLE_ID,
    _RACK_CARRIAGE_NOZZLE_ID,
    _RACK_EXTRUDER_ID,
    _RACK_NOZZLE_IDS,
    _RACK_POSITION_BASE,
    _RACK_WIRE_SLOTS,
    A2L_LITE_GLOBAL_BASE,
    A2L_LITE_NORMALIZED_AMS_ID,
    A2L_LITE_PHYSICAL_AMS_ID,
    RACK_POSITIONS,
    _rack_by_position,
    _rack_slot_is_eligible,
    a2l_lite_wire_ids,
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
from backend.app.services.bambu_mqtt_types import (
    _EXTRUDER_SLOT_EMPTY,
    _HMS_USER_ACTION_CODES,
    HMS_MQTT_VERIFY_FAILED,
    STAGE_NAMES,
    DryingCycleEnd,
    ExtruderSlot,
    FilaSwitchState,
    HMSError,
    KProfile,
    MQTTLogEntry,
    NozzleInfo,
    PrinterState,
    PrintOptions,
    get_stage_name,
)


class BambuMQTTClient(
    BambuMqttAmsReportMixin,
    BambuMqttStatusReportMixin,
    BambuMqttJobCommandsMixin,
    BambuMqttKProfileMixin,
    BambuMqttCommandsMixin,
):
    """MQTT client for Bambu Lab printer communication."""

    MQTT_PORT = 8883

    # Class-level cache: serial_number -> False when request topic is known unsupported.
    # Persists across client instances so reconnects don't re-trigger failed subscriptions.
    _request_topic_cache: dict[str, bool] = {}
    # serial_number -> consecutive disconnects seen shortly after subscribing to
    # the request topic. A SUBACK failure is the broker answering the question;
    # a disconnect is only circumstantial, and any drop inside the window looks
    # identical -- a network blip, the printer rebooting, the container being
    # stopped mid-probe. Latching on the first one costs ams_mapping capture for
    # the rest of the process on a printer that supports it perfectly well
    # (#2953). Require the drop to repeat before believing it; a printer that
    # really does refuse the topic answers the same way every time and pays one
    # extra reconnect for it.
    _request_topic_probe_failures: dict[str, int] = {}
    _REQUEST_TOPIC_PROBE_LIMIT: int = 2
    # Counter for generating unique MQTT client IDs across instances.
    _client_instance_counter: int = 0

    # #2582: how long to wait for the AMS telemetry to echo back an assignment
    # before declaring it un-confirmed. The printer re-broadcasts tray state
    # every few seconds (and register_assignment_verification nudges a fresh
    # pushall), so this only has to survive a couple of idle push intervals.
    ASSIGNMENT_VERIFY_TIMEOUT: float = 30.0

    def __init__(
        self,
        ip_address: str,
        serial_number: str,
        access_code: str,
        model: str | None = None,
        on_state_change: Callable[[PrinterState], None] | None = None,
        on_print_start: Callable[[dict], None] | None = None,
        on_print_complete: Callable[[dict], None] | None = None,
        on_ams_change: Callable[[list], None] | None = None,
        on_layer_change: Callable[[int], None] | None = None,
        on_print_progress: Callable[[int], None] | None = None,
        on_bed_temp_update: Callable[[float], None] | None = None,
        on_drying_complete: Callable[[int], None] | None = None,
        on_drying_cycle_end: Callable[[DryingCycleEnd], None] | None = None,
        on_print_running_observed: Callable[[dict], None] | None = None,
        on_finish_photo_moment: Callable[[dict], None] | None = None,
        on_assignment_verified: Callable[[int, int, bool, dict], None] | None = None,
        on_tray_change: Callable[[int, int], None] | None = None,
        on_fts_inlet_change: Callable[[int, str], None] | None = None,
    ):
        self.ip_address = ip_address
        self.serial_number = serial_number
        self.access_code = access_code
        self.model = model
        # Last value logged by _debug_on_change(), keyed by log site. See there.
        self._debug_last: dict[str, object] = {}
        # Störungen je Quelle (`hms`-Liste und `print_error`); state.hms_errors ist beides zusammen.
        self._hms_faults: list = []
        self._print_error_faults: list = []
        self.on_state_change = on_state_change
        self.on_print_start = on_print_start
        self.on_print_complete = on_print_complete
        self.on_ams_change = on_ams_change
        # Fired when an AMS is moved to the switch's other inlet, which changes
        # the nozzle it feeds and so invalidates its slots' K-profile bindings.
        self.on_fts_inlet_change = on_fts_inlet_change
        self.on_layer_change = on_layer_change
        # #2547: fired when `mc_percent` advances during a running print.
        # `on_layer_change` stops firing the instant the final layer starts, so
        # it is blind to the last few percent of a print — which is exactly the
        # window the finish-photo frame bank needs to keep refreshing through.
        # Progress is the one field that keeps ticking there and then freezes
        # before the end G-code runs, so banking on it stays inside the print.
        self.on_print_progress = on_print_progress
        self.on_bed_temp_update = on_bed_temp_update
        # #1349: fired when an AMS unit's dry_time falls from >0 to 0 — i.e.
        # the drying cycle just finished (auto- or manually-triggered).
        # Receives the AMS id of the unit that finished drying.
        self.on_drying_complete = on_drying_complete
        # #2863: fired on the same edge with what was seen of the cycle, so the
        # spools in that AMS can be stamped as dried.
        self.on_drying_cycle_end = on_drying_cycle_end
        # #1485 follow-up: fired the first time we see RUNNING state in a
        # session WHEN on_print_start was suppressed (PrintLab started mid-
        # print, the #1304 first-push guard skipped the start event). Lets
        # main.py capture a fresh timelapse baseline at restart-recovery
        # time so the completion-time snapshot-diff still works. Receives
        # the same shape as on_print_start (filename / subtask_name /
        # remaining_time / raw_data / ams_mapping).
        self.on_print_running_observed = on_print_running_observed
        # Fired for every entry appended to ``state.tray_change_log`` so main.py
        # can mirror it into ``active_print_sessions``. The in-memory log dies
        # with the process, and a long print outliving a restart would
        # otherwise lose the segment boundaries the usage tracker splits on.
        # Receives (global_tray_id, layer_num).
        self.on_tray_change = on_tray_change
        # #1721: fired the moment the printer enters the end-of-print
        # "Filament unloading" phase (stg_cur=22 while progress>=99 or
        # we've hit the last layer / remaining_time<=0). This is the
        # framing #1397 was after — toolhead parked, bed not yet
        # dropped — but reached via a clean state signal instead of
        # the per-layer M622 J1 macros which caused per-layer nozzle
        # parks on slicer profiles with Timelapse Type = Smooth.
        # A FINISH-state fallback below fires this same callback if
        # stage 22 never arrives (cancel mid-print, external-spool-
        # only prints, HMS halt before unload, firmware variants).
        self.on_finish_photo_moment = on_finish_photo_moment
        # #2582: fired after a spool assignment (ams_filament_setting +
        # extrusion_cali_sel) once the tray's telemetry either confirms the
        # push landed or a timeout elapses without it. Receives
        # (ams_id, tray_id, verified: bool, detail: dict). Lets the frontend
        # tell the user "loaded" vs "assignment didn't take" instead of the
        # historic fire-and-forget silence that made the AMS/Studio hand-off
        # feel random. See _check_assignment_verifications.
        self.on_assignment_verified = on_assignment_verified
        # Pending read-back verifications, keyed by (ams_id, tray_id). Each
        # value is the desired end-state we just pushed plus a monotonic
        # deadline. Populated by register_assignment_verification, drained by
        # _check_assignment_verifications on every AMS push.
        self._pending_assignments: dict[tuple[int, int], dict] = {}
        # Per-AMS previous dry_time, used to detect the falling edge above.
        # Seeded lazily as we observe each AMS unit.
        self._previous_dry_times: dict[int, int] = {}
        # Per-AMS monotonic stamp of the last time dry_time CHANGED value.
        # A live cycle's countdown ticks once a minute; a command the firmware
        # accepted but never actually started (observed on an H2D mid-print
        # with two AMS-HT cycles already running: the third unit's timer sat
        # frozen at its full duration) never ticks. dry_time > 0 with no tick
        # for DRY_COUNTDOWN_STALL_SECONDS and no active dry_status phase is
        # reported as dry_countdown_stalled so the UI can stop claiming an
        # active cycle that is not running.
        self._dry_time_changed_at: dict[int, float] = {}
        # Per-AMS active-cycle target params (filament + temp) we sent on the
        # last start. Bambu does not echo these back in the per-tick AMS push
        # — only the dry_time countdown — so we cache what we sent to drive
        # the UI badge. Cleared on stop or on the dry_time falling edge to 0.
        self._drying_targets: dict[int, dict[str, object]] = {}
        # AMS ids we have sent a stop for and not yet seen end. A stop always
        # ends a cycle far short of its duration, which on the telemetry alone
        # is indistinguishable from the firmware abandoning it — so the cycle-end
        # log would otherwise blame the printer for our own decision (#2770).
        self._drying_stops_sent: set[int] = set()
        # Per-AMS record of the cycle in progress: the highest dry_time seen,
        # whether its first minute was observed, and the target we sent for it.
        # The target is copied here when the countdown starts because a stop
        # drops _drying_targets before the cycle ends (#2863).
        self._dry_cycles: dict[int, dict[str, object]] = {}
        # Stage numbers this printer has reported that STAGE_NAMES has no entry
        # for, so each is reported once rather than on every transition into it.
        self._unnamed_stages_seen: set[int] = set()

        self.state = PrinterState()
        self._client: mqtt.Client | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._previous_gcode_state: str | None = None
        self._previous_gcode_file: str | None = None
        self._was_running: bool = False  # Track if we've seen RUNNING state for current print
        self._completion_triggered: bool = False  # Prevent duplicate completion triggers
        self._timelapse_during_print: bool = False  # Track if timelapse was active during this print
        # #1721: one-shot guard so the end-of-print stage-22 detector
        # and the FINISH-state fallback don't both fire on the same
        # print. Reset to False on every print start.
        self._finish_photo_captured: bool = False
        # #2702: one-shot re-request of the layer total. Armed at print start
        # when the starting frame carried no `total_layer_num`, spent on the
        # first layer advance that still has no denominator. Bambu firmware
        # only re-sends *changed* fields, so a total we never received (or
        # dropped) is only recoverable via a full pushall.
        self._total_layers_refresh_armed: bool = False
        # #2547 end-of-print telemetry probe state. `_armed` is cleared once the
        # window has run for a print so a late FINISH re-send can't reopen it.
        self._eop_probe_armed: bool = True
        self._eop_probe_open: bool = False
        self._eop_probe_frames: int = 0
        self._eop_probe_last: dict = {}
        self._last_valid_progress: float = 0.0  # Last non-zero progress (firmware resets on cancel)
        self._last_valid_layer_num: int = 0  # Last non-zero layer (firmware resets on cancel)
        # The subtask_id minted for the most recent start_print() command. The
        # printer echoes it back in status, but often not within the first few
        # seconds — so on_print_start uses this as the id source when the
        # printer hasn't reported it yet, letting queue/scheduled archives
        # persist a restart-stable id from the moment they dispatch (#1485).
        self.last_dispatch_subtask_id: str | None = None
        self._is_dual_nozzle: bool = False  # Set when device.extruder.info has >= 2 entries
        self._message_log: deque[MQTTLogEntry] = deque(maxlen=100)
        self._logging_enabled: bool = False
        self._last_message_time: float = 0.0  # Track when we last received a message
        # Bambuddy's own FTP uploads to this printer (#3538): an A1 publishes
        # nothing while it receives a large file, which is not a stale link.
        self._uploads_in_flight: int = 0
        self._last_upload_end: float = 0.0
        # Count of report-topic messages received since the last (re)connect.
        # Lets check_staleness() distinguish "printer never sent a status
        # report" (typically a wrong / mis-cased serial) from a normal quiet
        # gap mid-session. _zero_report_hint_logged keeps the actionable hint
        # to once per client lifetime so the stale loop doesn't spam it (#1465).
        self._report_messages_since_connect: int = 0
        self._zero_report_hint_logged: bool = False
        # Set by mark_power_off() to the gcode_state held just before we
        # optimistically forced the printer to "unknown" (#2629). Restored on
        # the next inbound message, because message traffic proves the power
        # was never actually cut. None whenever no power-off is presumed.
        self._state_before_power_off: str | None = None
        # Raw-message fan-out for VP MQTT bridge (non-proxy modes republish the
        # printer's pushes verbatim to slicers connected to a virtual printer).
        # Handlers receive (topic, payload_bytes) before JSON parsing.
        self._raw_message_handlers: list[Callable[[str, bytes], None]] = []
        self._disconnection_event: threading.Event | None = None
        self._previous_ams_hash: str | None = None  # Track AMS changes
        # Track external-spool (vt_tray) identity changes separately: the AMS
        # hash above covers only AMS units, so an external-spool-only filament
        # swap would never re-trigger inventory reconciliation (#2575).
        self._previous_vt_tray_hash: str | None = None

        # Cache AMS firmware/SN from get_version in case it arrives before AMS status
        # Key: ams_id (int). Value: {'sw_ver': str, 'sn': str}
        self._ams_version_cache: dict[int, dict[str, str]] = {}

        # Track which (ams_id, field) warnings have already been emitted this connection
        # so that missing-serial / missing-firmware warnings fire only once per connection.
        self._ams_version_warned: set[tuple[int | str, str]] = set()

        # K-profile command tracking. One entry per in-flight extrusion_cali_get,
        # keyed by the sequence_id we sent, so two concurrent requests for
        # different nozzle sizes can't steal each other's response (#1748).
        # Value: {"nozzle": str, "event": asyncio.Event, "profiles": list | None}.
        self._sequence_id: int = 0
        self._pending_kprofile_requests: dict[str, dict] = {}
        # The printer's calibration table, one bucket per nozzle diameter.
        #
        # An extrusion_cali_get response is the complete table for *one* nozzle
        # size, and the printer answers whoever asks — including BambuStudio,
        # whose queries land on the same report topic we subscribe to. Assigning
        # each response straight to state.kprofiles therefore let any single
        # answer stand for the whole printer: a GitHub backup probing
        # 0.2/0.4/0.6/0.8 in turn finished on 0.8, which holds no profiles on a
        # 0.4+0.6 machine, and left the list empty until something refilled it.
        # Measured on the maintainer's H2 on 2026-08-25, and visible on the AMS
        # card because H2-series trays carry no `k` of their own — the slot's
        # K value is resolved from cali_idx against exactly this list.
        #
        # Keyed by diameter so a response only ever replaces the bucket it
        # actually describes; state.kprofiles is then the union across buckets.
        # An empty answer for a nozzle the printer doesn't have empties that
        # bucket alone.
        self._kprofiles_by_nozzle: dict[str, list] = {}
        # Acks for K-profile *writes* (extrusion_cali_set / extrusion_cali_del),
        # keyed by the sequence_id we sent. The printer echoes it back, measured
        # on both an X1C and an H2D (#2718). Filled by the MQTT thread, drained
        # by await_cali_ack.
        self._pending_cali_acks: dict[str, dict | None] = {}
        # Acks for RFID re-reads (ams_get_rfid, and the M620 R gcode_line
        # fallback), keyed the same way. Drained by ams_refresh_tray (#3206).
        self._pending_rfid_acks: dict[str, dict | None] = {}

        # Identifies the one project_file *we* dispatched, so its echo on the
        # topic can be told apart from a slicer's. One-shot: consumed by the
        # first frame that matches. See _project_file_key.
        self._own_project_file_key: str | None = None

        # Xcam hold timers - OrcaSlicer pattern: ignore incoming data for 3 seconds after command
        # Key: module_name, Value: timestamp when command was sent
        self._xcam_hold_start: dict[str, float] = {}
        self._xcam_hold_time: float = 3.0  # Ignore incoming data for 3 seconds after command

        # Track last requested tray ID for H2D dual-nozzle printers
        # H2D only reports slot number (0-3) in tray_now, not global tray ID
        # We use our tracked value to resolve the correct global ID
        self._last_load_tray_id: int | None = None

        # Captured ams_mapping from print commands on the request topic
        # Intercepts slicer/PrintLab print commands to get the slot-to-tray mapping
        self._captured_ams_mapping: list[int] | None = None

        # True once we've seen (and normalised 16->6) an A2L AMS-Lite unit in the
        # AMS telemetry. Used to globalise the Lite's local `tray_now` to 24+slot.
        # See normalize_am_unit_id / a2l_lite_wire_ids and memory a2l-am-unit-16.
        self._has_a2l_am_unit: bool = False

        # Why the last connection attempt was refused by the printer, or None
        # when we have never seen a CONNACK failure since the last success.
        # Without this a rejected access code was completely invisible: paho
        # reports the follow-up disconnect as the generic "Unspecified error"
        # and `_on_connect`'s failure branch used to log nothing at all, so a
        # printer stuck in a reconnect loop looked identical whether it was
        # powered off, on the wrong IP, or refusing our credentials (#2698).
        # One of the CONNECT_ERROR_* slugs; the paired name is the paho reason
        # string, kept for the log line only.
        self.last_connect_error: str | None = None
        self.last_connect_error_name: str | None = None

        # Request topic subscription tracking
        # Some printer MQTT brokers (e.g. P1S, A1) reject subscriptions to the request
        # topic by killing the TCP connection. We detect this and gracefully degrade.
        # Check class-level cache first so new client instances don't retry known-bad subscriptions.
        self._request_topic_supported: bool = BambuMQTTClient._request_topic_cache.get(self.serial_number, True)
        self._request_topic_sub_mid: int | None = None
        self._request_topic_sub_time: float = 0.0
        self._request_topic_confirmed: bool = False

        # Developer mode probe: when the "fun" field is absent (A1/P1 printers),
        # we probe by sending an ams_filament_setting and checking the response.
        # "mqtt message verify failed" → dev mode OFF, success → dev mode ON.
        self._dev_mode_probed: bool = False
        self._dev_mode_needs_probe: bool = False  # True after seeing a pushall without "fun"
        self._dev_mode_probe_seq: str | None = None
        self._dev_mode_probe_time: float = 0.0  # monotonic timestamp when probe was sent
        self._dev_mode_probe_failures: int = 0  # consecutive unanswered probes
        # True while developer_mode=False came from HMS_MQTT_VERIFY_FAILED rather
        # than from the probe or the "fun" bit. The HMS is a latch, not a level:
        # the printer reports it until the fault clears, so when a later hms[]
        # arrives without it (user enabled Developer Mode and restarted the
        # printer) we drop back to "unknown" and let the probe re-run instead of
        # leaving a permanently-wrong False behind (#2732).
        self._dev_mode_from_hms: bool = False
        self._connect_time: float = 0.0  # monotonic timestamp of last _on_connect

        # Set when check_staleness() force-closes the socket to trigger reconnect.
        # Prevents _on_disconnect from redundantly broadcasting state (already done).
        self._stale_reconnecting: bool = False
        # Timestamp of last stale reconnect — prevents rapid-fire socket closes
        # when the frontend polls status faster than paho can reconnect.
        self._last_stale_reconnect: float = 0.0

        # Zombie session detection via ams_filament_setting response tracking (#887).
        # The dev-mode probe only runs on first connect; this catches zombie sessions
        # that develop later (telemetry flows but publishes silently fail).
        self._last_ams_cmd_time: float = 0.0  # monotonic time of last published command
        self._ams_cmd_unanswered: int = 0  # consecutive commands with no response

    @property
    def topic_subscribe(self) -> str:
        return f"device/{self.serial_number}/report"

    @property
    def topic_publish(self) -> str:
        return f"device/{self.serial_number}/request"

    @property
    def report_messages_since_connect(self) -> int:
        """Count of report-topic messages received since the latest (re)connect.

        Exposed for the connection diagnostic so it can distinguish "MQTT
        broker accepted us but the printer never published" (typically a
        wrong / mis-cased serial — #1622 follow-up to #1602) from a healthy
        bridge that happens to be idle right now. Zero immediately after a
        fresh connect is normal; zero after a full status push cycle is the
        wrong-serial failure mode.
        """
        return self._report_messages_since_connect

    # Maximum time (seconds) without a message before considering connection stale
    STALE_TIMEOUT = 60.0

    def begin_upload(self) -> None:
        """Bambuddy starts an FTP upload to this printer (#3538)."""
        self._uploads_in_flight += 1

    def end_upload(self) -> None:
        """The upload is over; the printer gets STALE_TIMEOUT from now to speak."""
        self._uploads_in_flight = max(0, self._uploads_in_flight - 1)
        self._last_upload_end = time.time()

    def is_stale(self) -> bool:
        """Check if the connection is stale (no messages for too long).

        Not while Bambuddy is uploading to the printer, nor within
        STALE_TIMEOUT after: an A1 says nothing over MQTT while it receives a
        large file, and the forced reconnect that silence used to trigger
        landed just before the print command, which then found the printer
        disconnected and failed the job (#3538).
        """
        if self._last_message_time == 0:
            return False  # Never received a message yet
        if self._uploads_in_flight > 0:
            return False
        time_since_last = time.time() - max(self._last_message_time, self._last_upload_end)
        return time_since_last > self.STALE_TIMEOUT

    def mark_power_off(self) -> bool:
        """Presume the printer lost power (smart plug switched off).

        Optimistic: it skips the MQTT stale timeout so the UI updates at once.
        The presumption is undone by ``_on_message`` if the printer keeps
        talking — inbound traffic proves the power was never cut (#2629).
        Returns True when the state was actually changed.
        """
        if not self.state.connected:
            return False
        previous = self.state.state
        # Blank the state BEFORE recording what to restore. This runs on the
        # event loop while _on_message runs on the paho thread, and the restore
        # is a two-step (read saved state, compare against "unknown"). Writing
        # "unknown" first means an interleaved message either sees no saved
        # state yet (and skips, leaving the next message to restore) or sees a
        # consistent pair — never a saved state paired with a live state it
        # then discards, which would strand the printer on "unknown".
        self.state.connected = False
        self.state.state = "unknown"
        # Only the first mark wins: a second call before any message arrives
        # must not overwrite the real state with the "unknown" it just wrote.
        # Nothing to restore if the state was already blank.
        if self._state_before_power_off is None and previous not in ("", "unknown"):
            self._state_before_power_off = previous
        return True

    def _restore_state_after_false_power_off(self) -> bool:
        """Undo a presumed power-off once the printer proves it is alive.

        ``connected`` self-heals on the next message, but ``state`` does not:
        it is only rewritten when a payload carries ``gcode_state``, and the
        steady-state ``push_status`` frames are partial. Without this the
        forced "unknown" sticks until a full pushall (a manual Force Refresh),
        and the queue scheduler treats the printer as not idle the whole time
        (#2629). Returns True when a state was restored.
        """
        previous = self._state_before_power_off
        self._state_before_power_off = None
        if previous is None or self.state.state != "unknown":
            return False
        logger.info(
            "[%s] Printer still responding after presumed power-off — restoring state %s",
            self.serial_number,
            previous,
        )
        self.state.state = previous
        return True

    # Minimum seconds between stale reconnect attempts.  Frontend polls
    # status every few seconds — without a cooldown, each poll would
    # force-close the socket before paho has time to reconnect.
    STALE_RECONNECT_COOLDOWN = 30.0

    def check_staleness(self) -> bool:
        """Check staleness and update connected state if stale. Returns True if connected."""
        if self.state.connected and self.is_stale():
            # Don't force-close again if we already did recently — give paho
            # time to reconnect and the printer time to send its first message.
            now = time.time()
            if now - self._last_stale_reconnect < self.STALE_RECONNECT_COOLDOWN:
                return self.state.connected

            logger.warning(
                f"[{self.serial_number}] Connection stale - no message for {now - self._last_message_time:.1f}s, forcing reconnect"
            )
            # A connection that keeps going stale without ever receiving a
            # status report is almost always a wrong or mis-cased serial
            # number — the broker accepts the connection and the subscription
            # regardless, but the printer publishes to device/<real-serial>/
            # report, which is case-sensitive. Surface that once so the user
            # has something actionable instead of an endless reconnect loop.
            # Only meaningful once the *current* session has had time to receive
            # something. _report_messages_since_connect is reset by _on_connect,
            # so a reconnect that lands microseconds before this check leaves it
            # at 0 for reasons that have nothing to do with the serial — which is
            # how a healthy P1S ended up being told to go check its serial number
            # 1 ms after reconnecting (#2732). Requiring STALE_TIMEOUT of silence
            # on this session means the hint only fires when the printer really
            # has published nothing to the topic we subscribed to.
            # _connect_time of 0 means we have no timestamp to judge by (never went
            # through _on_connect); fall back to the old unconditional behaviour
            # rather than silently swallowing the hint.
            session_too_young = self._connect_time > 0 and (time.monotonic() - self._connect_time) < self.STALE_TIMEOUT
            if self._report_messages_since_connect == 0 and not session_too_young and not self._zero_report_hint_logged:
                self._zero_report_hint_logged = True
                logger.warning(
                    "[%s] Connected and subscribed, but the printer has sent zero "
                    "status reports. The most common cause is a wrong or mis-cased "
                    "serial number — the device/<serial>/report MQTT topic is "
                    "case-sensitive. Verify the serial number configured in PrintLab "
                    "exactly matches the printer.",
                    self.serial_number,
                )
            self._last_stale_reconnect = now
            self.state.connected = False
            if self.on_state_change:
                self.on_state_change(self.state)
            # Route based on caller thread — see force_reconnect_stale_session.
            # check_staleness is normally called from FastAPI handlers (async,
            # gets the hard-reset path) but the dispatcher exists for safety.
            self._stale_reconnecting = True
            self._reset_client_for_reconnect()
        return self.state.connected

    def force_reconnect_stale_session(self, reason: str) -> None:
        # Heals the #887/#936/#1136 half-broken session: telemetry keeps
        # arriving but our publishes don't reach the printer.
        #
        # Two routing paths:
        #
        # Async-context callers (queue dispatch deadline)
        #   → full client teardown + fresh client_id. Wipes paho's client-side
        #     QoS 1 queue, which is exactly the #1136 reproducer: an unacked
        #     `project_file` from the broken session would otherwise replay on
        #     reconnect, mixing stale commands into the next dispatch and
        #     triggering 0500_4003 SD R/W on the printer.
        #
        # Paho-network-thread callers (dev-mode probe and ams_filament_setting
        # zombie detection, both inside `_update_state`)
        #   → socket-close fallback. There is no running loop on that thread to
        #     hand the rebuilt client, so close the socket and let paho's own
        #     loop detect the broken connection and auto-reconnect (same
        #     instance, same client_id — queue replay is theoretically possible
        #     here but those paths have always done socket-close and #1136 was
        #     specifically triggered from the dispatch path).
        logger.warning("[%s] Forcing MQTT reconnect: %s", self.serial_number, reason)
        self._stale_reconnecting = True
        self.state.connected = False
        if self.on_state_change:
            self.on_state_change(self.state)
        self._reset_client_for_reconnect()

    def _reset_client_for_reconnect(self) -> None:
        """Route between hard-reset and socket-close based on caller thread.

        Hard-reset (preferred) rebuilds the client, and the rebuild needs a
        running loop to hand to ``connect()``. ``asyncio.get_running_loop()``
        answers that and identifies the caller in one go — paho's callback
        thread has no loop; every legitimate hard-reset caller (FastAPI
        handlers, background async tasks) does."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        if loop is not None:
            self._loop = loop
            self._hard_reset_client()
        else:
            self._socket_close_for_reconnect()

    def _hard_reset_client(self) -> None:
        """Tear down the paho client entirely and rebuild it with a fresh
        client_id, so the broker drops the old session and paho's local
        QoS 1 queue is gone. Must NOT be called from paho's network thread.
        Caller is responsible for setting ``_stale_reconnecting`` and
        broadcasting the disconnected state.

        Returns as fast as it can build a client: the old one's teardown is
        handed off rather than waited on, because waiting on it is what
        stopped the event loop in #3068. See ``retire_paho_client``."""
        old_client = self._client
        self._client = None
        if old_client is not None:
            retire_paho_client(old_client, self.serial_number)
        # Skip reconnect if no asyncio loop is available (test environment or
        # pre-init). The next initial connect() call from PrinterManager will
        # set up the client fresh.
        if self._loop is None:
            return
        try:
            self.connect(loop=self._loop)
        except Exception as e:
            logger.error("[%s] Hard reset reconnect failed: %s", self.serial_number, e)

    def _socket_close_for_reconnect(self) -> None:
        """Close the underlying socket so paho's loop thread detects the
        broken connection and triggers auto-reconnect on the SAME client
        instance. Safe to call from paho's own network thread (the loop
        polls the socket on every iteration and handles a closed socket
        gracefully). Used as a fallback when hard-reset isn't safe; queue
        replay remains theoretically possible here but #1136 specifically
        traced through the dispatch-deadline path which now hard-resets."""
        if self._client:
            try:
                sock = self._client.socket()
                if sock:
                    sock.close()
            except Exception:
                logger.debug("Could not close the socket before reconnecting", exc_info=True)

    def _on_connect(self, client, userdata, flags, rc, properties=None):
        if rc == 0:
            self.state.connected = True
            self.last_connect_error = None
            self.last_connect_error_name = None
            self._stale_reconnecting = False  # Clear stale-reconnect flag on successful connect
            # A dropped-and-restored MQTT session means the presumed power-off was
            # real (or at least that the printer restarted): there is nothing
            # legitimate left to restore, and the printer will send a full status
            # push shortly. Dropping the saved state keeps a stale one from being
            # broadcast ahead of the first real report (#2629, #1679).
            self._state_before_power_off = None
            # Reset per-connection warning state so warnings fire once per (re)connection
            self._ams_version_warned = set()
            # Preserve cached developer_mode across auto-reconnects to avoid
            # re-probing on every reconnect.  The probe (ams_filament_setting to
            # ext slot) can destabilize some firmware MQTT brokers, causing a
            # reconnect → probe → disconnect feedback loop (#887).  Only probe
            # once when developer_mode is truly unknown (first connect).
            # Reset probe tracking so stale timeout state doesn't carry over.
            self._dev_mode_probed = False
            self._dev_mode_needs_probe = False
            self._dev_mode_probe_seq = None
            self._dev_mode_probe_time = 0.0
            self._dev_mode_probe_failures = 0
            self._connect_time = time.monotonic()
            self._report_messages_since_connect = 0
            self._last_ams_cmd_time = 0.0
            self._ams_cmd_unanswered = 0
            # Drop any assignment verifications that were mid-flight before the
            # reconnect — their deadlines are stale and the tray state we would
            # compare against is about to be re-pushed from scratch (#2582).
            # Dropping is silent (no failure event) on purpose.
            self._pending_assignments.clear()
            client.subscribe(self.topic_subscribe)
            # Subscribe to request topic for ams_mapping capture (if supported by broker)
            if self._request_topic_supported:
                result, mid = client.subscribe(self.topic_publish)
                if result == mqtt.MQTT_ERR_SUCCESS:
                    self._request_topic_sub_mid = mid
                    self._request_topic_sub_time = time.time()
                    self._request_topic_confirmed = False
                else:
                    logger.warning(
                        "[%s] Failed to send request topic subscription",
                        self.serial_number,
                    )
                    self._request_topic_supported = False
                    BambuMQTTClient._request_topic_cache[self.serial_number] = False
            # Request full status update (includes nozzle info in push_status response)
            self._request_push_all()
            # Request firmware version info
            self._request_version()
            # Note: get_accessories returns stale nozzle data on H2D, so we don't use it.
            # The correct nozzle data comes from push_status.
            # Prime K-profile request (Bambu printers often ignore first request)
            self._prime_kprofile_request()
            # Immediately broadcast connection state change
            if self.on_state_change:
                self.on_state_change(self.state)
        else:
            self.state.connected = False
            self._record_connect_refusal(rc)

    def _record_connect_refusal(self, rc) -> None:
        """Log and remember why the printer refused the MQTT connection.

        The failure branch of ``_on_connect`` used to be a bare
        ``connected = False``, which threw away the only signal that says
        *why* a printer never comes online. The user-visible result was a
        30-second reconnect loop logging nothing but paho's generic
        ``MQTT disconnected: rc=Unspecified error`` — indistinguishable from a
        powered-off printer, so "my printer won't print" reports could not be
        triaged without a round trip (#2698).

        Never logs the access code itself; the code is the likely culprit but
        printing it would put a credential in every support bundle.
        """
        code = getattr(rc, "value", rc)
        name = rc.getName() if hasattr(rc, "getName") else str(rc)
        self.last_connect_error_name = name
        if isinstance(code, int) and code in _CONNACK_AUTH_REJECTED:
            self.last_connect_error = CONNECT_ERROR_AUTH_REJECTED
            logger.warning(
                "[%s] MQTT connection refused by the printer: %s (code %s). The access code "
                "or serial number is wrong — the access code changes every time LAN Only or "
                "Developer Mode is toggled, so re-read it from the printer's screen.",
                self.serial_number,
                name,
                code,
            )
        else:
            self.last_connect_error = CONNECT_ERROR_REFUSED
            logger.warning(
                "[%s] MQTT connection refused by the printer: %s (code %s).",
                self.serial_number,
                name,
                code,
            )

    def _on_subscribe(self, client, userdata, mid, reason_code_list, properties=None):
        """Handle SUBACK responses to detect request topic subscription rejection."""
        if mid == self._request_topic_sub_mid:
            for rc in reason_code_list:
                if rc.is_failure:
                    logger.warning(
                        "[%s] Request topic subscription rejected (code=%d: %s). "
                        "ams_mapping capture from slicer-initiated prints unavailable.",
                        self.serial_number,
                        rc.value,
                        rc.getName(),
                    )
                    self._request_topic_supported = False
                    BambuMQTTClient._request_topic_cache[self.serial_number] = False
                else:
                    logger.info(
                        "[%s] Request topic subscription accepted. "
                        "ams_mapping capture enabled for slicer-initiated prints.",
                        self.serial_number,
                    )
                    self._request_topic_confirmed = True
                    BambuMQTTClient._request_topic_cache[self.serial_number] = True
                    BambuMQTTClient._request_topic_probe_failures.pop(self.serial_number, None)
            self._request_topic_sub_mid = None
            self._request_topic_sub_time = 0.0

    def _on_disconnect(self, client, userdata, disconnect_flags=None, rc=None, properties=None):
        # Always unblock disconnect() callers, regardless of whether we suppress
        # the state broadcast below.  disconnect() sets _disconnection_event and
        # waits on it — every callback path must fire it.
        if self._disconnection_event:
            self._disconnection_event.set()

        # If we intentionally closed the socket for stale reconnect, don't broadcast
        # another state change — check_staleness() already set connected=False and
        # notified the UI.  Just log and let paho auto-reconnect.
        if self._stale_reconnecting:
            logger.info(
                "[%s] Disconnect callback after stale reconnect (expected), rc=%s",
                self.serial_number,
                rc,
            )
            return

        # Ignore spurious disconnect callbacks if we've received a message recently
        # Paho-mqtt sometimes fires disconnect callbacks while the connection is still active.
        # BUT: never suppress error disconnects (keepalive timeout, connection lost, etc.)
        # — only suppress when rc indicates a clean/normal disconnect.
        is_error_disconnect = rc is not None and hasattr(rc, "is_failure") and rc.is_failure
        time_since_last_message = time.time() - self._last_message_time
        if not is_error_disconnect and time_since_last_message < 10.0 and self._last_message_time > 0:
            logger.debug(
                f"[{self.serial_number}] Ignoring spurious disconnect (last message {time_since_last_message:.1f}s ago)"
            )
            return

        # Carry the last CONNACK refusal into the disconnect line. paho reports
        # the drop that follows a refused CONNACK as "Unspecified error", so on
        # its own this line says nothing useful about a printer that is looping
        # on bad credentials — and this is the line that fills a support bundle
        # (#2698).
        if self.last_connect_error:
            logger.warning(
                "[%s] MQTT disconnected: rc=%s, flags=%s (last connection attempt was refused: %s)",
                self.serial_number,
                rc,
                disconnect_flags,
                self.last_connect_error_name,
            )
        else:
            logger.warning("[%s] MQTT disconnected: rc=%s, flags=%s", self.serial_number, rc, disconnect_flags)

        # Detect if request topic subscription caused the disconnect.
        # If we just subscribed and got disconnected before any SUBACK confirmation,
        # the broker likely killed the connection due to the unauthorized subscription.
        if (
            self._request_topic_sub_time > 0
            and not self._request_topic_confirmed
            and time.time() - self._request_topic_sub_time < 10.0
            # A disconnect we asked for says nothing about the subscription.
            and self._disconnection_event is None
        ):
            failures = BambuMQTTClient._request_topic_probe_failures.get(self.serial_number, 0) + 1
            BambuMQTTClient._request_topic_probe_failures[self.serial_number] = failures
            if failures >= BambuMQTTClient._REQUEST_TOPIC_PROBE_LIMIT:
                logger.warning(
                    "[%s] Disconnected shortly after request topic subscription %d times. "
                    "Disabling request topic for this printer — ams_mapping capture from "
                    "slicer-initiated prints is unavailable, and their filament will be "
                    "attributed from the printer's own tray reporting instead.",
                    self.serial_number,
                    failures,
                )
                self._request_topic_supported = False
                BambuMQTTClient._request_topic_cache[self.serial_number] = False
            else:
                logger.info(
                    "[%s] Disconnected shortly after request topic subscription (%d/%d). "
                    "Retrying it on the next connection before giving up.",
                    self.serial_number,
                    failures,
                    BambuMQTTClient._REQUEST_TOPIC_PROBE_LIMIT,
                )
        self._request_topic_sub_mid = None
        self._request_topic_sub_time = 0.0

        self.state.connected = False
        if self.on_state_change:
            self.on_state_change(self.state)

    def _on_message(self, client, userdata, msg):
        for handler in self._raw_message_handlers:
            try:
                handler(msg.topic, msg.payload)
            except Exception:
                logger.exception(
                    "[%s] raw-message handler crashed for topic=%s",
                    self.serial_number,
                    msg.topic,
                )
        try:
            try:
                raw = msg.payload.decode()
            except UnicodeDecodeError:
                # Some firmware versions (e.g. A1 Mini 01.07.02.00) send payloads
                # with non-UTF-8 bytes. Replace invalid bytes to keep JSON parseable.
                raw = msg.payload.decode(errors="replace")
                logger.warning(
                    "[%s] MQTT payload contained non-UTF-8 bytes (topic=%s, len=%d)",
                    self.serial_number,
                    msg.topic,
                    len(msg.payload),
                )
            payload = json.loads(raw)
            # Track last message time - receiving a message proves we're connected
            self._last_message_time = time.time()
            self.state.connected = True

            # Intercept request-topic messages (print commands from slicer/PrintLab)
            if msg.topic == self.topic_publish:
                # Record it before returning. This topic carries every command
                # travelling *to* the printer, including the ones Bambu Studio
                # sends, and it used to be the one thing an MQTT capture could
                # never show -- which is why "what does Studio put in the drying
                # command?" had no answer from a user's log (#2774). Filed as
                # "out" so the direction filter groups it with our own commands
                # rather than with printer telemetry; anything sent through
                # send_command lands twice, once on publish and once on the
                # broker's echo, and the pair is itself evidence the command
                # reached the broker.
                if self._logging_enabled:
                    self._message_log.append(
                        MQTTLogEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            topic=msg.topic,
                            direction="out",
                            payload=payload,
                        )
                    )
                self._handle_request_message(payload)
                return

            # Count status reports per connection so check_staleness() can tell
            # "printer never sent a report" apart from a mid-session quiet gap.
            if msg.topic == self.topic_subscribe:
                self._report_messages_since_connect += 1
                # Only report-topic traffic proves the *printer* is alive — the
                # request topic also carries slicer/PrintLab commands.
                if self._state_before_power_off is not None:
                    if self._restore_state_after_false_power_off() and self.on_state_change:
                        self.on_state_change(self.state)

            # Log message if logging is enabled
            if self._logging_enabled:
                self._message_log.append(
                    MQTTLogEntry(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        topic=msg.topic,
                        direction="in",
                        payload=payload,
                    )
                )
            self._process_message(payload)
        except json.JSONDecodeError:
            pass  # Ignore non-JSON MQTT messages (e.g. binary or malformed payloads)

    def _handle_request_message(self, data: dict) -> None:
        """Intercept print commands on the request topic to capture ams_mapping."""
        print_data = data.get("print", {})
        if not isinstance(print_data, dict):
            return
        command = print_data.get("command", "")
        if command == "project_file":
            # Where the dispatcher put the sliced file. Captured for every
            # project_file, ours included: we publish to this same topic and
            # subscribe to it, so whoever dispatched last wins, which is exactly
            # the print the archive lookup is about to go looking for (#2780).
            url = print_data.get("url")
            if isinstance(url, str) and url:
                self.state.current_project_url = url
                self.state.last_project_url = url
            if "ams_mapping" in print_data:
                self._captured_ams_mapping = self._resolve_captured_mapping(print_data)
                logger.info(
                    "[%s] Captured ams_mapping from print command: %s",
                    self.serial_number,
                    self._captured_ams_mapping,
                )
            # Diagnostic for #1162 follow-up (X2D + FTS routing): when a
            # slicer-launched project_file passes through the request topic,
            # log the full payload so we can diff Studio's field set against
            # ours.
            #
            # This used to read `sequence_id != "20000"`, on the belief that
            # 20000 was ours alone. It is not: 20000 is the slicer convention
            # PrintLab adopted -- bind_server documents the slicer sending it
            # during detect, and measured on the wire OrcaSlicer dispatched
            # 20000 then 20001 while BambuStudio was on 20009/20010, both
            # counting up from the same base. So the test swallowed whichever
            # slicer dispatch happened to land on 20000, which on a fresh
            # slicer start is the first one. Match our own dispatch instead.
            if self._project_file_key(print_data) == self._own_project_file_key:
                self._own_project_file_key = None
            else:
                logger.info(
                    "[%s] External project_file payload: %s",
                    self.serial_number,
                    json.dumps(print_data),
                )

    def _capture_report_project_file(self, print_data: dict) -> None:
        """Read a print's destination off a ``project_file`` *response* (#1820).

        ``_handle_request_message`` only ever sees the request topic, so a print
        started from the printer's own touchscreen -- which publishes nothing --
        left ``current_project_url`` at None, and the storage verdict fell
        through to the ``sdcard`` fallback for the one case it was written for.
        On an H2S that flag is True (its "card" is the internal eMMC), so the
        verdict came back reachable and the ~110-connection sweep ran in full.

        The printer does announce it: an unsolicited ``project_file`` response
        on the report topic, ~2 s before ``gcode_state`` reaches PREPARE,
        carrying ``file:///userdata/model/history/<name>.gcode.3mf``.

        This also covers an install nobody had in view: some brokers refuse the
        request-topic subscription, and on those no print of any kind has ever
        populated the field.

        Both kinds of ``project_file`` on this topic are read -- the printer's
        echo of a dispatch and a screen start -- because both name the
        destination in ``url``, which is the only thing the verdict wants. What
        this must NOT do is reuse ``_handle_request_message``'s "External
        project_file payload" diagnostic: our own dispatch is echoed on *both*
        topics, the request-topic echo arrives first and clears
        ``_own_project_file_key``, so by the time this frame lands the key is
        already None and every PrintLab-started print would log itself as
        someone else's.
        """
        # Same shape as _handle_request_message: the frame is whatever the
        # printer put on the wire, and this is the first thing to touch it.
        if not isinstance(print_data, dict) or print_data.get("command") != "project_file":
            return
        # A refused dispatch names a file that was never written. Acting on it
        # would pin an archive on a destination nothing ever went to.
        if print_data.get("result") != "SUCCESS":
            return
        url = print_data.get("url")
        if not isinstance(url, str) or not url:
            return
        if self.state.current_project_url != url:
            logger.info(
                "[%s] Print destination from the report topic: %s",
                self.serial_number,
                url,
            )
        self.state.current_project_url = url
        self.state.last_project_url = url
        # On a screen start this frame is the only place the mapping appears --
        # no slicer ever sent one. Fill a gap only: when the request topic
        # already captured this print's mapping that copy is the slicer's own,
        # and the echo can arrive without the field at all.
        if self._captured_ams_mapping is None and isinstance(print_data.get("ams_mapping"), list):
            self._captured_ams_mapping = self._resolve_captured_mapping(print_data)
            logger.info(
                "[%s] Captured ams_mapping from print response: %s",
                self.serial_number,
                self._captured_ams_mapping,
            )

    def _resolve_captured_mapping(self, print_data: dict) -> object:
        """The ``ams_mapping`` of a project_file, with external spools resolved
        from its ``ams_mapping2`` (#3166)."""
        from backend.app.utils.printer_models import is_dual_nozzle_model

        return resolve_external_spools_in_mapping(
            print_data.get("ams_mapping"),
            print_data.get("ams_mapping2"),
            self._is_dual_nozzle or is_dual_nozzle_model(self.model),
        )

    @staticmethod
    def _project_file_key(print_data: dict) -> str:
        """Identity of a project_file dispatch, for telling ours from a slicer's.

        Sequence id alone cannot do it -- every slicer counts up from the same
        20000 -- so this also carries the file and its destination, which differ
        between any two real dispatches.
        """
        return "|".join(str(print_data.get(field, "")) for field in ("sequence_id", "file", "url", "subtask_name"))

    def _debug_on_change(self, key: str, value: object, msg: str, *args: object) -> None:
        """``logger.debug``, but only when ``value`` differs from the last call for ``key``.

        The state dumps in the push_status handler fire whenever their field is
        *present* in the frame — and a full push_status carries every field, so
        they fire on every frame regardless of whether anything changed. Several
        even say "updated" or "changes" in their own comment while doing nothing
        of the sort.

        On one printer that is ~1.5 lines/s and nobody noticed. On the 19-printer
        farm in #2555 it is ~100 lines/s, which fills the 5 MB log inside five
        minutes: the reporter enabled debug logging as asked and the support
        bundle came back holding under five minutes of history, almost none of it
        about the queue problem we were chasing. 27,727 of its 29,830 lines were
        these dumps.

        Deduplicating on the value keeps every transition — which is the only part
        anyone reads these lines for — and drops the steady-state repetition.
        ``value`` must capture everything interpolated into ``msg``, or a change
        will be swallowed; pass a tuple when the message renders several fields.
        """
        if not logger.isEnabledFor(logging.DEBUG):
            # Debug logging is toggled at RUNTIME (POST /support/debug-logging),
            # and these clients outlive the toggle. Letting INFO-level frames warm
            # the cache would be self-defeating: the operator turns debug on
            # precisely to see the printer's current state, and a cache already
            # holding every steady-state value would suppress that baseline until
            # something happened to change. On an idle printer the bundle would
            # come back with none of these lines at all.
            #
            # So while debug is off we record nothing and drop whatever we had.
            # Every enable then starts cold and dumps a full baseline on the next
            # frame, exactly as it did before this method existed.
            self._debug_last.clear()
            return
        if self._debug_last.get(key) == value:
            return
        self._debug_last[key] = value
        logger.debug(msg, *args)

    def _process_message(self, payload: dict):
        """Process incoming MQTT message from printer."""
        # Handle top-level AMS data (comes outside of "print" key)
        # Wrap in try/except to prevent breaking the MQTT connection
        if "ams" in payload:
            try:
                self._handle_ams_data(payload["ams"])
            except Exception as e:
                logger.error("[%s] Error handling AMS data: %s", self.serial_number, e, exc_info=True)

        # Handle xcam data (camera settings and AI detection) at top level
        if "xcam" in payload:
            xcam_data = payload["xcam"]
            logger.debug("[%s] Received xcam data at top level: %s", self.serial_number, xcam_data)
            self._parse_xcam_data(xcam_data)
            # Fire state change callback for top-level xcam (not nested in "print")
            if "print" not in payload and self.on_state_change:
                self.on_state_change(self.state)

        # Handle system responses (accessories info, etc.)
        if "system" in payload:
            system_data = payload["system"]
            logger.debug("[%s] Received system data: %s", self.serial_number, system_data)
            self._handle_system_response(system_data)

        # Handle info responses (firmware version info from get_version command)
        if "info" in payload:
            info_data = payload["info"]
            if isinstance(info_data, dict) and info_data.get("command") == "get_version":
                self._handle_version_info(info_data)

        # Parse WiFi signal at top level (some printers send it here)
        if "wifi_signal" in payload:
            wifi_signal = payload["wifi_signal"]
            if isinstance(wifi_signal, (int, float)):
                self.state.wifi_signal = int(wifi_signal)
            elif isinstance(wifi_signal, str):
                try:
                    self.state.wifi_signal = int(wifi_signal.replace("dBm", "").strip())
                except ValueError:
                    pass  # Ignore unparseable wifi_signal strings; field is non-critical

            # Detect ethernet: wifi_signal == -90 is a sentinel for "WiFi disabled/ethernet"
            from backend.app.utils.printer_models import has_ethernet

            if has_ethernet(self.model):
                self.state.wired_network = self.state.wifi_signal == -90

        # Parse developer LAN mode from top-level "fun" field
        # Some firmware versions send "fun" at the top level, others inside "print"
        if "fun" in payload:
            try:
                fun_val = payload["fun"]
                fun_int = fun_val if isinstance(fun_val, int) else int(fun_val, 16)
                self.state.developer_mode = (fun_int & 0x20000000) == 0
            except (ValueError, TypeError):
                pass

        if "print" in payload:
            print_data = payload["print"]

            # Before anything reads the state: this is where a touchscreen-
            # started print announces where its file lives, and the print-start
            # handler asks ~2 s later (#1820).
            self._capture_report_project_file(print_data)

            # Check if xcam is nested inside print data
            if "xcam" in print_data:
                logger.debug("[%s] Found xcam inside print data: %s", self.serial_number, print_data["xcam"])
                self._parse_xcam_data(print_data["xcam"])

            # Log when we see gcode_state changes
            if "gcode_state" in print_data:
                logger.debug(
                    f"[{self.serial_number}] Received gcode_state: {print_data.get('gcode_state')}, "
                    f"gcode_file: {print_data.get('gcode_file')}, subtask_name: {print_data.get('subtask_name')}"
                )

            # AMS Filament Backup state lives in bit 18 of top-level print.cfg on
            # new-protocol printers. Verified against OrcaSlicer's
            # DeviceManager.cpp:4961 SetAutoRefillEnabled(get_flag_bits(cfg, 18))
            # and live H2D ON/OFF capture 2026-06-20.
            #
            # Hold-timer guard: when the user just toggled via the badge, the
            # next 1-2 push_status frames may still carry the printer's OLD cfg
            # for ~3 s before the firmware reflects the change. Without this
            # gate the UI would flicker ON→OFF→ON. Same pattern xcam uses.
            # Only from a status frame: a project_file ack echoes our own
            # `"cfg": "0"` back, which read as "printer says backup is OFF" and
            # stuck on every family that doesn't repeat `cfg` in its periodic
            # frames — P1S, A1, A1 Mini, A2L (#3040).
            new_backup = (
                parse_ams_filament_backup_from_cfg(print_data.get("cfg"))
                if is_printer_status_frame(print_data)
                else None
            )
            if new_backup is not None and new_backup != self.state.ams_filament_backup:
                hold_start = self._xcam_hold_start.get("print_option_auto_switch_filament")
                if hold_start is not None and (time.time() - hold_start) <= self._xcam_hold_time:
                    logger.debug(
                        "[%s] AMS Filament Backup push ignored (hold active for %.1fs)",
                        self.serial_number,
                        time.time() - hold_start,
                    )
                else:
                    logger.info(
                        "[%s] AMS Filament Backup: %s",
                        self.serial_number,
                        "ON" if new_backup else "OFF",
                    )
                    self.state.ams_filament_backup = new_backup
                    self._xcam_hold_start.pop("print_option_auto_switch_filament", None)

            ams_refill.note_report(self.state, print_data)

            # Detect dual-nozzle BEFORE processing AMS data (tray_now disambiguation needs it)
            # device.extruder.info with >= 2 entries only exists on dual-nozzle printers (H2D, H2D Pro)
            if not self._is_dual_nozzle and "device" in print_data:
                dev = print_data.get("device")
                if isinstance(dev, dict):
                    ext_info = dev.get("extruder", {}).get("info", [])
                    if isinstance(ext_info, list) and len(ext_info) >= 2:
                        self._is_dual_nozzle = True
                        logger.info("[%s] Detected dual-nozzle printer from device.extruder.info", self.serial_number)

            # Must run before _handle_ams_data: the per-AMS inlet binding is read
            # out of the AMS info bits, but only means anything once we know a
            # switch is installed. Parsing them the other way round would lose
            # the binding on every frame where the two arrive together.
            self._parse_fila_switch(print_data)

            # Handle AMS data that comes inside print key
            if "ams" in print_data:
                try:
                    self._handle_ams_data(print_data["ams"])
                except Exception as e:
                    logger.error("[%s] Error handling AMS data from print: %s", self.serial_number, e, exc_info=True)

            # Handle vir_slot (H2-series external spool data) — list of external trays
            # Process vir_slot FIRST so it takes priority over vt_tray
            if "vir_slot" in print_data:
                vir_slot = print_data["vir_slot"]
                if isinstance(vir_slot, list) and vir_slot:
                    # Fix: single-nozzle printers (X1C, P1S, A1) report their single
                    # external slot with id=255 in vir_slot, but tray_now=254 when active.
                    # Remap id=255→254 for single-slot printers so active detection works.
                    # Dual-nozzle (H2D) has 2 slots: id=254 (Ext-L) and id=255 (Ext-R).
                    if len(vir_slot) == 1 and str(vir_slot[0].get("id", "")) == "255":
                        vir_slot[0]["id"] = "254"
                    self.state.raw_data["vt_tray"] = vir_slot

            # Handle vt_tray (virtual tray / external spool) data
            # Only use vt_tray if vir_slot is NOT in this message AND we don't already
            # have vir_slot data (H2-series sends vt_tray as a single active spool dict
            # which would overwrite the correct multi-slot vir_slot data)
            if "vt_tray" in print_data and "vir_slot" not in print_data:
                vt_tray = print_data["vt_tray"]
                existing = self.state.raw_data.get("vt_tray")
                # Don't let a single-spool vt_tray dict overwrite multi-slot vir_slot data
                if isinstance(vt_tray, dict) and isinstance(existing, list) and len(existing) > 1:
                    pass  # Keep the vir_slot data
                else:
                    if isinstance(vt_tray, dict):
                        vt_tray = [vt_tray]
                    self.state.raw_data["vt_tray"] = vt_tray

            # The regular AMS change-hash (in _handle_ams_data) only sees AMS
            # units, and _handle_ams_data runs before this block — so a change
            # to the external spool alone (e.g. swapping generic TPU for generic
            # ABS on the printer) never re-triggers on_ams_change, leaving a
            # stale inventory assignment on the ams_id=255 slot (#2575). Detect
            # external-spool identity changes here and fire the same callback.
            self._maybe_trigger_external_spool_change()

            # Parse ams_status directly from print data (NOT from print.ams)
            # ams_status is a combined value: lower 8 bits = sub status, bits 8-15 = main status
            # Main status: 0=idle, 1=filament_change, 2=rfid_identifying, 3=assist, 4=calibration
            # Sub status (when main=1): 2=heating, 3=AMS feeding, 4=retract, 6=push, 7=purge
            if "ams_status" in print_data:
                raw_ams_status = print_data["ams_status"]
                if isinstance(raw_ams_status, str):
                    try:
                        self.state.ams_status = int(raw_ams_status)
                    except ValueError:
                        self.state.ams_status = 0
                else:
                    self.state.ams_status = raw_ams_status if raw_ams_status is not None else 0

                # Compute main and sub status
                self.state.ams_status_sub = self.state.ams_status & 0xFF
                self.state.ams_status_main = (self.state.ams_status >> 8) & 0xFF

                # Log when ams_status changes (for filament change tracking debug)
                self._debug_on_change(
                    "ams_status:print",
                    self.state.ams_status,
                    "[%s] ams_status: %s (main=%s, sub=%s)",
                    self.serial_number,
                    self.state.ams_status,
                    self.state.ams_status_main,
                    self.state.ams_status_sub,
                )

            # Check for command responses
            if "command" in print_data:
                cmd = print_data.get("command")
                logger.debug("[%s] Received command response: %s", self.serial_number, cmd)
                if cmd in ("extrusion_cali_set", "extrusion_cali_del"):
                    # INFO, not debug: this is the printer's verdict on a write
                    # the user just made, and it was invisible in support
                    # bundles for as long as it sat at DEBUG (#2718). Same
                    # reasoning as ams_filament_drying below.
                    logger.info(
                        "[%s] %s response: result=%s reason=%s seq=%s",
                        self.serial_number,
                        cmd,
                        print_data.get("result"),
                        print_data.get("reason", ""),
                        print_data.get("sequence_id"),
                    )
                    logger.debug("[%s] %s full response: %s", self.serial_number, cmd, print_data)
                    ack_seq = str(print_data.get("sequence_id", ""))
                    if ack_seq in self._pending_cali_acks:
                        self._pending_cali_acks[ack_seq] = print_data
                elif cmd in ("extrusion_cali_sel", "ams_filament_setting"):
                    logger.debug("[%s] %s response: %s", self.serial_number, cmd, print_data)
                    # A refused ams_filament_setting is the printer's verdict on
                    # a write the user just made, and at DEBUG it never reached
                    # a support bundle: #2756 reported six manual Configure Slot
                    # attempts on an X1C, each returning HTTP 200 with the
                    # read-back still showing the previous profile, and no
                    # record of what the printer said about any of them. Same
                    # promotion as extrusion_cali_set (#2718) and
                    # ams_filament_drying (#1447) — but only on a non-success,
                    # because unlike those two this command is not rare: every
                    # spool assignment and every K-profile re-apply sends one,
                    # so promoting each ack would bury the interesting line.
                    #
                    # The developer-mode probe is excluded. It sends this exact
                    # command to the external slot precisely to see it refused
                    # on P1 firmware, so its failure is a normal reading rather
                    # than a fault. Its response is still matched below (this
                    # runs before _handle_dev_mode_probe_response clears the
                    # seq), and user-initiated commands can't be mistaken for
                    # it — they publish a hardcoded sequence_id of "0".
                    result = print_data.get("result")
                    is_dev_mode_probe = (
                        self._dev_mode_probe_seq is not None
                        and print_data.get("sequence_id") == self._dev_mode_probe_seq
                    )
                    if (
                        cmd == "ams_filament_setting"
                        and not is_dev_mode_probe
                        and isinstance(result, str)
                        and result.lower() != "success"
                    ):
                        logger.info(
                            "[%s] ams_filament_setting refused: result=%s reason=%s ams_id=%s tray_id=%s",
                            self.serial_number,
                            result,
                            print_data.get("reason", ""),
                            print_data.get("ams_id"),
                            print_data.get("tray_id"),
                        )
                # AMS drying responses are rare (user-initiated only) and the
                # full payload — including `result` and any `reason` code —
                # is the only way to diagnose silent rejections like #1447.
                # INFO level so the body lands in support bundles by default.
                elif cmd == "ams_filament_drying":
                    logger.info("[%s] ams_filament_drying response: %s", self.serial_number, print_data)
                # RFID re-reads are user-initiated and rare, and a refusal was
                # invisible until #3206 (X1Plus answering FAIL / ERROR STATE).
                # gcode_line acks are only of interest when they answer our
                # M620 R fallback, so those are matched by sequence_id alone.
                ack_seq = str(print_data.get("sequence_id", ""))
                if (
                    cmd in ("ams_get_rfid", "gcode_line")
                    and ack_seq in self._pending_rfid_acks
                    and "result" in print_data
                ):
                    logger.info(
                        "[%s] %s response: result=%s reason=%s seq=%s",
                        self.serial_number,
                        cmd,
                        print_data.get("result"),
                        print_data.get("reason", ""),
                        ack_seq,
                    )
                    self._pending_rfid_acks[ack_seq] = print_data
                # Check for developer mode probe response
                if (
                    cmd == "ams_filament_setting"
                    and self._dev_mode_probe_seq is not None
                    and print_data.get("sequence_id") == self._dev_mode_probe_seq
                ):
                    self._handle_dev_mode_probe_response(print_data)
                # Track user-initiated ams_filament_setting responses (#887
                # zombie detection). Reset both the timer AND the unanswered
                # counter on ANY response — the response proves the channel is
                # alive, so the counter must not stay armed even when the
                # watchdog already zeroed `_last_ams_cmd_time` on a previous
                # tick. The original `and self._last_ams_cmd_time > 0` guard
                # caused #1164: one sluggish response (>10s) would set the
                # counter to 1 and zero the timer; the late response arrived
                # but was ignored by this branch (timer is 0); the counter
                # stayed at 1 indefinitely; the very next slow response —
                # possibly hours later, on a totally unrelated command — would
                # take it to 2 and force-reconnect, surfacing as "filament
                # config doesn't reach the printer ~6 changes in".
                elif cmd == "ams_filament_setting":
                    self._last_ams_cmd_time = 0.0
                    self._ams_cmd_unanswered = 0
            is_kprofile_response = "command" in print_data and print_data.get("command") == "extrusion_cali_get"
            if is_kprofile_response:
                self._handle_kprofile_response(print_data)

            # An extrusion_cali_get response echoes the *requested* nozzle
            # diameter (get_kprofiles probes 0.2/0.4/0.6/0.8 in turn), not the
            # installed hardware. Feeding it to _update_state clobbered the real
            # nozzle size (#2663) — typically leaving 0.8, the last size probed,
            # which then failed the #1899 dispatch guard. The response carries no
            # status telemetry, so skip it; the true nozzle comes from pushall.
            # (Same reasoning as get_accessories in _handle_system_response.)
            if not is_kprofile_response:
                self._update_state(print_data)

    def _handle_system_response(self, data: dict):
        """Handle system responses including accessories info.

        Note: get_accessories returns stale/incorrect nozzle_type data on H2D.
        The correct nozzle data comes from push_status, so we don't update
        nozzle type/diameter from get_accessories. We just log the response
        for debugging purposes.
        """
        command = data.get("command")

        if command == "get_accessories":
            # Log response for debugging - but DON'T use it to update nozzle data
            # because it returns stale values (e.g., 'stainless_steel' when the
            # actual nozzle is 'HH01' hardened steel high-flow)
            logger.debug("[%s] Accessories response (not used for nozzle data): %s", self.serial_number, data)

    def _handle_version_info(self, data: dict):
        """Handle version info response from get_version command.

        Parses firmware version from the 'ota' module in the module list.
        Also extracts AMS unit firmware versions from AMS modules and stores
        them on the corresponding AMS unit in raw_data so the status route can
        expose them to the frontend.

        AMS module naming conventions (numeric suffix is the AMS unit ID):
        - ``ams/<id>``  – original AMS
        - ``n3f/<id>``  – AMS 2 Pro (H2D Pro and similar)
        - ``n3s/<id>``  – AMS HT (H2D Pro and similar)

        Message format:
        {
            "command": "get_version",
            "module": [
                {"name": "ota", "sw_ver": "01.08.05.00"},
                {"name": "rv1126", "sw_ver": "00.00.14.74"},
                {"name": "ams/0", "sw_ver": "00.00.06.96", "sn": "ABC123"},
                {"name": "n3f/0", "sw_ver": "03.00.21.29", "sn": "19C06A552504488"},
                {"name": "n3s/128", "sw_ver": "03.00.21.29", "sn": "19F06A561801096"},
                ...
            ]
        }
        """
        modules = data.get("module", [])
        if not isinstance(modules, list):
            return

        state_changed = False
        for module in modules:
            if not isinstance(module, dict):
                continue
            if module.get("name") == "ota":
                version = module.get("sw_ver")
                if version:
                    old_version = self.state.firmware_version
                    self.state.firmware_version = version
                    if old_version != version:
                        logger.info("[%s] Firmware version: %s", self.serial_number, version)
                    state_changed = True
                break

        # Extract AMS unit firmware versions from AMS modules.
        # See module-level _AMS_MODULE_PREFIXES for supported naming conventions.
        # Always cache regardless of whether AMS data has arrived yet — get_version
        # often arrives before the first push_status, so caching must be unconditional.
        ams_raw = self.state.raw_data.get("ams")
        for module in modules:
            if not isinstance(module, dict):
                continue
            name = module.get("name", "")
            if not any(name.startswith(prefix) for prefix in _AMS_MODULE_PREFIXES):
                continue
            try:
                ams_id = int(name.split("/", 1)[1])
            except (ValueError, IndexError):
                continue
            sw_ver = module.get("sw_ver", "")
            sn = module.get("sn", "")

            # Extract module type from prefix (e.g. "ams/0" → "ams", "n3f/0" → "n3f")
            module_type = name.split("/", 1)[0]

            # Always cache so _apply_ams_version_cache can apply it when AMS data arrives
            if sw_ver or sn or module_type:
                self._ams_version_cache[ams_id] = {"sw_ver": sw_ver, "sn": sn, "module_type": module_type}
                state_changed = True

            # Also directly update any AMS unit already present in raw_data
            if ams_raw and isinstance(ams_raw, list):
                for ams_unit in ams_raw:
                    if not isinstance(ams_unit, dict):
                        continue
                    try:
                        unit_id = int(ams_unit.get("id")) if ams_unit.get("id") is not None else None
                    except (ValueError, TypeError):
                        unit_id = None
                    if unit_id == ams_id:
                        if sw_ver:
                            ams_unit["sw_ver"] = sw_ver
                            logger.debug("[%s] AMS %s firmware: %s", self.serial_number, ams_id, sw_ver)
                        # Only set sn from version info if not already present in AMS data
                        if sn and not ams_unit.get("sn"):
                            ams_unit["sn"] = sn
                        if module_type:
                            ams_unit["module_type"] = module_type
                        break

        # Trigger state change callback AFTER both loops so AMS sn/sw_ver are
        # included in the broadcast (not just the printer firmware version).
        if state_changed and self.on_state_change:
            self.on_state_change(self.state)

        # Warn if any AMS unit is still missing serial number or firmware version
        # after processing the version info response. Warn only once per connection
        # to avoid repeated noise on older firmware that doesn't report these fields.
        if ams_raw and isinstance(ams_raw, list):
            for ams_unit in ams_raw:
                if not isinstance(ams_unit, dict):
                    continue
                ams_id = ams_unit.get("id", "?")
                if not ams_unit.get("sn") and not ams_unit.get("serial_number"):
                    key = (ams_id, "sn")
                    if key not in self._ams_version_warned:
                        self._ams_version_warned.add(key)
                        logger.warning(
                            "[%s] AMS unit %s: serial number not available in version info",
                            self.serial_number,
                            ams_id,
                        )
                if not ams_unit.get("sw_ver"):
                    key = (ams_id, "sw_ver")
                    if key not in self._ams_version_warned:
                        self._ams_version_warned.add(key)
                        logger.warning(
                            "[%s] AMS unit %s: firmware version not available in version info",
                            self.serial_number,
                            ams_id,
                        )

    def _request_push_all(self):
        """Request full status update from printer."""
        if self._client:
            message = {"pushing": {"command": "pushall"}}
            self._client.publish(self.topic_publish, json.dumps(message), qos=1)

    def _probe_developer_mode(self):
        """Probe developer mode by sending an ams_filament_setting for the external slot.

        Some printers (A1/P1 series) never send the "fun" field in MQTT status.
        For these, we detect developer mode by sending a harmless command and
        checking whether the printer accepts or rejects it:
        - result="success" → developer mode ON (commands accepted)
        - result="failed", reason="mqtt message verify failed" → developer mode OFF

        The probe re-sends the current external slot configuration so it's a no-op
        when the command succeeds. If there's no external slot data yet, we send a
        reset (empty filament) which is also safe.
        """
        if not self._client or not self.state.connected:
            return
        self._dev_mode_probed = True
        self._dev_mode_probe_time = time.monotonic()
        self._sequence_id += 1
        seq = str(self._sequence_id)
        self._dev_mode_probe_seq = seq

        # Build probe command: re-send current external slot config (no-op on success)
        vt_tray = self.state.raw_data.get("vt_tray", []) if self.state.raw_data else []
        current = vt_tray[0] if vt_tray else {}

        command = {
            "print": {
                "command": "ams_filament_setting",
                "ams_id": 255,
                "tray_id": 0,
                "slot_id": 0,
                "tray_info_idx": current.get("tray_info_idx", ""),
                "tray_type": current.get("tray_type", ""),
                "tray_sub_brands": current.get("tray_sub_brands", ""),
                "tray_color": current.get("tray_color", "00000000"),
                "nozzle_temp_min": current.get("nozzle_temp_min", 0),
                "nozzle_temp_max": current.get("nozzle_temp_max", 0),
                "sequence_id": seq,
            }
        }
        setting_id = current.get("setting_id")
        if setting_id:
            command["print"]["setting_id"] = setting_id

        logger.info("[%s] Probing developer mode via ams_filament_setting (seq=%s)", self.serial_number, seq)
        self._client.publish(self.topic_publish, json.dumps(command), qos=1)

    def _apply_mqtt_verify_state(self, verify_failed: bool) -> None:
        """Reconcile developer_mode with the printer's own command-verification verdict.

        ``HMS_MQTT_VERIFY_FAILED`` is the only *direct* evidence we ever get that
        control commands are being refused, so it outranks the probe in both
        directions:

        * present  → developer_mode is definitively False, whatever the probe
          concluded. The probe can only read the response to its own
          ``ams_filament_setting``; on P1 firmware a refusal is reported here
          instead, so the probe answers ENABLED while every print silently dies
          (#2732).
        * gone again → drop the HMS-derived False back to unknown and re-arm the
          probe, so a user who enables Developer Mode and restarts the printer
          isn't stuck behind a verdict nothing would ever revisit.

        A False that came from the probe or the ``fun`` bit is left alone — this
        only ever unwinds its own latch.
        """
        if verify_failed:
            if not self._dev_mode_from_hms:
                logger.warning(
                    "[%s] Printer reported HMS %s (MQTT command verification failed): it is "
                    "rejecting control commands, so prints, temperature changes and filament "
                    "loads will be ignored. Enable Developer Mode on the printer and restart it.",
                    self.serial_number,
                    HMS_MQTT_VERIFY_FAILED,
                )
            self._dev_mode_from_hms = True
            self.state.developer_mode = False
            return

        if not self._dev_mode_from_hms:
            return
        logger.info(
            "[%s] HMS %s cleared — re-probing developer mode",
            self.serial_number,
            HMS_MQTT_VERIFY_FAILED,
        )
        self._dev_mode_from_hms = False
        self.state.developer_mode = None
        self._dev_mode_probed = False
        self._dev_mode_needs_probe = False

    def _handle_dev_mode_probe_response(self, data: dict):
        """Handle response to the developer mode probe command.

        Sets developer_mode based on whether the printer accepted or rejected the command.

        Three outcomes, not two. An explicit ``success`` proves commands are
        accepted and an explicit verify-failure proves they are not, but anything
        else proves nothing — P1S firmware 01.10.00.00 answers this probe with a
        bare ``{"command": "ams_filament_setting", "sequence_id": "3"}`` and no
        ``result`` at all, while refusing every control command and reporting
        ``HMS_MQTT_VERIFY_FAILED`` instead. Reading that empty response as ENABLED
        is what put ``developer_mode: pass`` in the support bundle of a printer
        that had not accepted a command all day (#2732). Leaving it unknown makes
        the connection diagnostic report ``skip``, which is the honest answer.
        """
        self._dev_mode_probe_seq = None  # One-shot: don't match future responses
        self._dev_mode_probe_failures = 0  # Reset on any response
        result = data.get("result", "")
        reason = data.get("reason", "")

        if result == "failed" and "verify failed" in reason:
            self.state.developer_mode = False
            logger.info("[%s] Developer mode probe: DISABLED (reason=%r)", self.serial_number, reason)
        elif str(result).lower() == "success":
            self.state.developer_mode = True
            logger.info("[%s] Developer mode probe: ENABLED (result=%r)", self.serial_number, result)
        else:
            # An HMS verdict already recorded here is real evidence; don't let an
            # inconclusive probe response wipe it back to unknown.
            if not self._dev_mode_from_hms:
                self.state.developer_mode = None
            logger.info(
                "[%s] Developer mode probe: INCONCLUSIVE (result=%r, reason=%r) — "
                "the printer neither confirmed nor refused the command",
                self.serial_number,
                result,
                reason,
            )

        if self.on_state_change:
            self.on_state_change(self.state)

    def _request_version(self):
        """Request firmware version info from printer."""
        if self._client:
            self._sequence_id += 1
            message = {
                "info": {
                    "sequence_id": str(self._sequence_id),
                    "command": "get_version",
                }
            }
            logger.debug("[%s] Requesting firmware version info", self.serial_number)
            self._client.publish(self.topic_publish, json.dumps(message), qos=1)

    def request_status_update(self) -> bool:
        """Request a full status update from the printer (public API).

        Sends both pushall and get_accessories commands to refresh all data
        including nozzle hardware info.

        Returns:
            True if the request was sent, False if not connected.
        """
        if not self._client or not self.state.connected:
            logger.warning("[%s] request_status_update: not connected", self.serial_number)
            return False
        logger.debug("[%s] Requesting status update (pushall)", self.serial_number)
        self._request_push_all()
        # Note: get_accessories returns stale nozzle data on H2D.
        # The correct nozzle data comes from push_status response.
        return True

    def _request_accessories(self):
        """Request accessories info (nozzle type, etc.) from printer."""
        if self._client:
            self._sequence_id += 1
            message = {
                "system": {
                    "sequence_id": str(self._sequence_id),
                    "command": "get_accessories",
                    "accessory_type": "none",
                }
            }
            logger.debug("[%s] Requesting accessories info", self.serial_number)
            self._client.publish(self.topic_publish, json.dumps(message), qos=1)

    def _prime_kprofile_request(self):
        """Send a priming K-profile request on connect.

        Bambu printers often ignore the first K-profile request after connection,
        so we send a dummy request on connect to 'prime' the system.
        """
        if self._client:
            self._sequence_id += 1
            command = {
                "print": {
                    "command": "extrusion_cali_get",
                    "filament_id": "",
                    "nozzle_diameter": "0.4",
                    "sequence_id": str(self._sequence_id),
                }
            }
            logger.debug("[%s] Sending K-profile priming request", self.serial_number)
            self._client.publish(self.topic_publish, json.dumps(command), qos=1)

    def connect(self, loop: asyncio.AbstractEventLoop | None = None):
        """Connect to the printer MQTT broker.

        Args:
            loop: The asyncio event loop to use for thread-safe callbacks.
                  If not provided, will try to get the running loop.
        """
        self._loop = loop
        BambuMQTTClient._client_instance_counter += 1
        client_id = f"printlab_{self.serial_number}_{os.getpid()}_{BambuMQTTClient._client_instance_counter}"
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            protocol=mqtt.MQTTv311,
        )

        # Bambu's broker has racy PUBACK matching with paho's QoS=1 inflight
        # tracking (#1164). The default ceiling of 20 wedges sessions after
        # ~16-20 cumulative commands; lifting it well above any realistic
        # session count keeps QoS=1 working without changing wire-protocol
        # behaviour across printer models.
        self._client.max_inflight_messages_set(1000)

        self._client.username_pw_set("bblp", self.access_code)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_subscribe = self._on_subscribe
        self._client.on_message = self._on_message

        # TLS setup: the printer's broker presents a certificate signed by Bambu's
        # own device CA, which is in no system trust store. Verifying it against
        # the system CAs fails every handshake before the login is even sent — the
        # printer then never connects and logs no CONNACK refusal (v2.0.59-v2.0.70
        # regression). Same as FTPS (bambu_ftp.py) and the camera (camera.py):
        # encrypt, but do not verify. The CERT_REQUIRED default of T8h-03 is meant
        # for user-run brokers (mqtt_smart_plug.py, mqtt_relay.py), not printers.
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE  # noqa: S501 - Bambu device CA, see above
        # Same reasoning as ImplicitFTP_TLS in bambu_ftp.py: create_default_context()
        # inherits its protocol floor from the OpenSSL build instead of declaring one.
        # Every Bambu broker measured (X1C, H2D on :8883) speaks TLS 1.2 and refuses
        # 1.0/1.1/1.3, so this floor is a no-op on the wire and closes the gap on
        # bare-metal installs whose build allows TLS 1.0.
        ssl_context.minimum_version = ssl.TLSVersion.TLSv1_2
        self._client.tls_set_context(ssl_context)

        # Backoff reconnects to avoid tight reconnect loops on unstable brokers.
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)

        # Keepalive: paho sends PINGREQs at this interval, broker considers
        # client dead at 1.5x.  30s is a good balance — fast enough to detect
        # real network loss (45s), not so aggressive that transient hiccups
        # trigger false disconnects.  Stale detection (60s no messages) handles
        # the P1S/P1P firmware bug where the broker stops publishing but the
        # TCP connection stays alive.
        self._client.connect_async(self.ip_address, self.MQTT_PORT, keepalive=30)
        self._client.loop_start()

    def disconnect(self, timeout: float = 0):
        """Disconnect from the printer.

        Waits up to *timeout* for paho to report the disconnect, then lets the
        client go without joining its network thread — the callers are route
        handlers (printer edited, deleted, disconnected by hand) running on the
        asyncio thread, and that join has no bound (#3068)."""
        if self._client:
            old_client = self._client
            self._disconnection_event = threading.Event()
            old_client.disconnect()
            # The callback that sets this fires on paho's thread, so it has to
            # be given its window before retire_paho_client detaches it.
            self._disconnection_event.wait(timeout=timeout)
            self._client = None
            retire_paho_client(old_client, self.serial_number)
            self.state.connected = False
            # Deliberately no on_state_change here. paho's disconnect callback
            # used to land during the join, but `_on_disconnect` suppresses
            # itself for a clean disconnect of a printer that reported within
            # the last 10s -- which is every healthy printer -- so a
            # hand-disconnected printer never broadcast one. Announcing it now
            # would fire the connected→disconnected edge in
            # `on_printer_status_change` and notify the user their printer went
            # offline a minute after they disconnected it on purpose (#1752).
            # The callers drop the client from the manager anyway, so the next
            # status read already shows it gone.

    def send_command(self, command: dict):
        """Send a command to the printer."""
        if self._client and self.state.connected:
            # Log outgoing message if logging is enabled
            if self._logging_enabled:
                self._message_log.append(
                    MQTTLogEntry(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        topic=self.topic_publish,
                        direction="out",
                        payload=command,
                    )
                )
            self._client.publish(self.topic_publish, json.dumps(command), qos=1)

    def enable_logging(self, enabled: bool = True):
        """Enable or disable MQTT message logging."""
        self._logging_enabled = enabled
        # Don't clear logs when stopping - user can manually clear with clear_logs()

    def get_logs(self) -> list[MQTTLogEntry]:
        """Get all logged MQTT messages."""
        return list(self._message_log)

    def clear_logs(self):
        """Clear the message log."""
        self._message_log.clear()

    @property
    def logging_enabled(self) -> bool:
        """Check if logging is enabled."""
        return self._logging_enabled

    def register_raw_message_handler(self, handler: Callable[[str, bytes], None]) -> None:
        """Register a handler invoked for every incoming MQTT message.

        Used by the VP MQTT bridge to republish the printer's report pushes to
        slicers connected to a virtual printer in non-proxy mode. Handlers run
        on paho's network thread and must not block; exceptions are caught.
        """
        if handler not in self._raw_message_handlers:
            self._raw_message_handlers.append(handler)

    def unregister_raw_message_handler(self, handler: Callable[[str, bytes], None]) -> None:
        """Unregister a previously-registered raw-message handler."""
        try:
            self._raw_message_handlers.remove(handler)
        except ValueError:
            pass

    def publish_raw(self, topic: str, payload: bytes | str, qos: int = 1) -> bool:
        """Publish a pre-formed payload directly to the printer's MQTT broker.

        Used by the VP MQTT bridge to forward slicer-originated commands without
        going through send_command's sequence-id mangling. Returns False if the
        underlying paho client isn't ready.
        """
        if self._client is None:
            return False
        try:
            info = self._client.publish(topic, payload, qos=qos)
            return info.rc == mqtt.MQTT_ERR_SUCCESS
        except Exception:
            logger.exception("[%s] publish_raw failed for topic=%s", self.serial_number, topic)
            return False
