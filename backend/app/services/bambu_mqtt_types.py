"""Zustandstypen, Datenklassen und Stage-Namen für den Bambu Lab MQTT-Client."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DryingCycleEnd:
    """What PrintLab saw of one AMS drying cycle, reported when it ends (#2863).

    ``peak_minutes`` is the highest ``dry_time`` observed during the cycle and
    ``remaining_minutes`` the last one before the drop to 0. ``start_seen`` says
    whether the countdown was watched from its first minute; when it was not
    (PrintLab started mid-cycle) the peak is only a lower bound on the length.
    ``target_temp`` / ``target_hours`` are known only for cycles PrintLab itself
    started, because the printer never echoes them.
    """

    ams_id: int
    remaining_minutes: int
    peak_minutes: int
    start_seen: bool
    target_temp: int | None = None
    target_hours: int | None = None


@dataclass
class MQTTLogEntry:
    """Log entry for MQTT message debugging."""

    timestamp: str
    topic: str
    direction: str  # "in" or "out"
    payload: dict


@dataclass
class HMSError:
    """Health Management System error from printer."""

    code: str
    attr: int  # Attribute value for constructing wiki URL
    module: int
    severity: int
    description: str | None = None
    actions: list[str] = field(default_factory=list)
    job_id: str | None = None
    full_code: str = ""


_HMS_USER_ACTION_CODES: frozenset[str] = frozenset(
    {
        "0300_400C",  # "The task was canceled."
        "0500_400E",  # "Printing was cancelled."
    }
)

HMS_MQTT_VERIFY_FAILED: str = "0500050000010007"


@dataclass
class KProfile:
    """Pressure advance (K) calibration profile from printer."""

    slot_id: int
    extruder_id: int
    nozzle_id: str
    nozzle_diameter: str
    filament_id: str
    name: str
    k_value: str
    n_coef: str = "0.000000"
    ams_id: int = 0
    tray_id: int = -1
    setting_id: str | None = None


@dataclass
class NozzleInfo:
    """Nozzle hardware configuration."""

    nozzle_type: str = ""  # "stainless_steel" or "hardened_steel"
    nozzle_diameter: str = ""  # e.g., "0.4"


@dataclass
class FilaSwitchState:
    """Filament Track Switch (FTS) accessory state."""

    installed: bool = False
    in_slots: list[int] = field(default_factory=list)
    out_extruders: list[int] = field(default_factory=list)
    stat: int = 0  # CaliStatus: 0 = idle, 1 = calibration stepping
    info: int = 0  # bit 0 = inlet has filament

    def inlet_slot(self, inlet: str) -> tuple[int, int] | None:
        """Decode ``in`` for inlet ``"A"`` or ``"B"`` into ``(ams_id, slot)``."""
        index = {"A": 1, "B": 0}.get(inlet.upper())
        if index is None or index >= len(self.in_slots):
            return None
        raw = self.in_slots[index]
        if raw < 0:
            return None
        return (raw >> 8) & 0xFF, raw & 0xFF


_EXTRUDER_SLOT_EMPTY = 0xFFFF


@dataclass
class ExtruderSlot:
    """Which AMS slot an extruder is currently fed from."""

    ams_id: int | None = None
    slot_id: int | None = None
    has_filament: bool = False

    def holds(self, ams_id: int, slot_id: int) -> bool:
        """True when this extruder is fed from exactly ``(ams_id, slot_id)``."""
        return self.ams_id == ams_id and self.slot_id == slot_id


@dataclass
class PrintOptions:
    """AI detection and print options from xcam data."""

    spaghetti_detector: bool = False
    print_halt: bool = False
    halt_print_sensitivity: str = "medium"
    first_layer_inspector: bool = False
    printing_monitor: bool = False
    buildplate_marker_detector: bool = False
    allow_skip_parts: bool = False
    nozzle_clumping_detector: bool = True
    nozzle_clumping_sensitivity: str = "medium"
    pileup_detector: bool = True
    pileup_sensitivity: str = "medium"
    airprint_detector: bool = True
    airprint_sensitivity: str = "medium"
    auto_recovery_step_loss: bool = True
    filament_tangle_detect: bool = False


@dataclass
class PrinterState:
    connected: bool = False
    state: str = "unknown"
    current_print: str | None = None
    subtask_name: str | None = None
    progress: float = 0.0
    remaining_time: int = 0
    layer_num: int = 0
    total_layers: int = 0
    temperatures: dict = field(default_factory=dict)
    raw_data: dict = field(default_factory=dict)
    gcode_file: str | None = None
    subtask_id: str | None = None
    hms_errors: list = field(default_factory=list)
    kprofiles: list = field(default_factory=list)
    sdcard: bool = False
    sdcard_reported: bool = False
    store_to_sdcard: bool = False
    current_project_url: str | None = None
    last_project_url: str | None = None
    timelapse: bool = False
    ipcam: bool = False
    wifi_signal: int | None = None
    wired_network: bool = False
    door_open: bool = False
    nozzles: list = field(default_factory=lambda: [NozzleInfo(), NozzleInfo()])
    print_options: PrintOptions = field(default_factory=PrintOptions)
    stg_cur: int = -1
    stg: list = field(default_factory=list)
    airduct_mode: int = 0
    speed_level: int = 2
    chamber_light: bool = False
    active_extruder: int = 0
    tray_now: int = 255
    tray_tar: int = 255
    tray_pre: int = 255
    last_loaded_tray: int = -1
    pending_tray_target: int | None = None
    ams_status: int = 0
    ams_status_main: int = 0
    ams_status_sub: int = 0
    mc_print_sub_stage: int = 0
    ams_mapping: list = field(default_factory=list)
    ams_extruder_map: dict = field(default_factory=dict)
    fila_switch: FilaSwitchState = field(default_factory=lambda: FilaSwitchState())
    ams_switch_inlet: dict = field(default_factory=dict)
    extruder_slots: dict = field(default_factory=dict)
    dispatched_plate_id: int | None = None
    dispatched_subtask: str | None = None
    h2d_extruder_snow: dict = field(default_factory=dict)
    nozzle_rack: list = field(default_factory=list)
    nozzle_rack_src_id: int | None = None
    nozzle_rack_tar_id: int | None = None
    last_ams_update: float = 0.0
    printable_objects: dict = field(default_factory=dict)
    skipped_objects: list = field(default_factory=list)
    cooling_fan_speed: int | None = None
    big_fan1_speed: int | None = None
    big_fan2_speed: int | None = None
    heatbreak_fan_speed: int | None = None
    left_aux_fan_speed: int | None = None
    exhaust_fan_present: bool = False
    tray_change_log: list = field(default_factory=list)
    firmware_version: str | None = None
    developer_mode: bool | None = None
    ams_filament_backup: bool | None = None
    # Ersatzrollen am Drucker (services/ams_refill.py): von Hand änderbar, Ketten, bestätigte Gruppen, Antworten.
    refill_manual: bool = False
    refill_chains: list = field(default_factory=list)
    refill_groups: list | None = None
    refill_replies: dict = field(default_factory=dict)


STAGE_NAMES = {
    0: "Printing",
    1: "Auto bed leveling",
    2: "Heatbed preheating",
    3: "Vibration compensation",
    4: "Changing filament",
    5: "M400 pause",
    6: "Paused (filament ran out)",
    7: "Heating nozzle",
    8: "Calibrating dynamic flow",
    9: "Scanning bed surface",
    10: "Inspecting first layer",
    11: "Identifying build plate type",
    12: "Calibrating Micro Lidar",
    13: "Homing toolhead",
    14: "Cleaning nozzle tip",
    15: "Checking extruder temperature",
    16: "Paused by the user",
    17: "Pause (front cover fall off)",
    18: "Calibrating the micro lidar",
    19: "Calibrating flow ratio",
    20: "Pause (nozzle temperature malfunction)",
    21: "Pause (heatbed temperature malfunction)",
    22: "Filament unloading",
    23: "Pause (step loss)",
    24: "Filament loading",
    25: "Motor noise cancellation",
    26: "Pause (AMS offline)",
    27: "Pause (low speed of the heatbreak fan)",
    28: "Pause (chamber temperature control problem)",
    29: "Cooling chamber",
    30: "Pause (Gcode inserted by user)",
    31: "Motor noise showoff",
    32: "Pause (nozzle clumping)",
    33: "Pause (cutter error)",
    34: "Pause (first layer error)",
    35: "Pause (nozzle clog)",
    36: "Measuring motion precision",
    37: "Enhancing motion precision",
    38: "Measure motion accuracy",
    39: "Nozzle offset calibration",
    40: "High temperature auto bed leveling",
    41: "Auto Check: Quick Release Lever",
    42: "Auto Check: Door and Upper Cover",
    43: "Laser Calibration",
    44: "Auto Check: Platform",
    45: "Confirming BirdsEye Camera location",
    46: "Calibrating BirdsEye Camera",
    47: "Auto bed leveling - phase 1",
    48: "Auto bed leveling - phase 2",
    49: "Heating chamber",
    50: "Adjusting heatbed temperature",
    51: "Printing calibration lines",
    52: "Auto Check: Material",
    53: "Live View Camera Calibration",
    54: "Waiting for heatbed temperature",
    55: "Auto Check: Material Position",
    56: "Cutting Module Offset Calibration",
    57: "Measuring Surface",
    58: "Thermal Preconditioning",
    59: "Homing Blade Holder",
    60: "Calibrating Camera Offset",
    61: "Calibrating Blade Holder Position",
    62: "Hotend Pick and Place Test",
    63: "Waiting for Chamber temperature",
    64: "Preparing Hotend",
    65: "Calibrating nozzle clumping detection",
    66: "Purifying the chamber air",
    67: "Measuring Rotary Attachment",
    68: "The toolhead moves above the purge chute",
    69: "Cooling down the nozzle",
    70: "The toolhead moves to the center of the heatbed",
    71: "Active Arc Fitting",
    72: "Hotend Type Detection",
    73: "Build plate alignment detection",
    74: "Heatbed surface foreign object detection",
    75: "Heatbed underside foreign object detection",
    76: "Pre-extrusion before printing",
    77: "Preparing AMS",
}


def get_stage_name(stage: int) -> str:
    """Get human-readable stage name from stage number."""
    try:
        return STAGE_NAMES.get(stage, f"Unknown stage ({stage})")
    except TypeError:
        return f"Unknown stage ({stage})"
