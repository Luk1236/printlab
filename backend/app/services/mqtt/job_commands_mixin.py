"""Startet und stoppt Druckaufträge, Kalibrierung und Trocknung und setzt Druckoptionen.

Ausgelagert aus ``bambu_mqtt.py``; Teil von ``BambuMQTTClient``.
"""

import json
import logging
import time

from backend.app.services.bambu_mapping import (
    _RACK_NOZZLE_IDS,
    A2L_LITE_NORMALIZED_AMS_ID,
    a2l_lite_wire_ids,
    resolve_rack_nozzle_mapping,
)
from backend.app.services.mqtt.commands_mixin import _ACTIVE_PRINT_STATES

logger = logging.getLogger("backend.app.services.bambu_mqtt")


class BambuMqttJobCommandsMixin:
    """Startet und stoppt Druckaufträge, Kalibrierung und Trocknung und setzt Druckoptionen."""

    def start_print(
        self,
        filename: str,
        plate_id: int = 1,
        ams_mapping: list[int] | None = None,
        bed_levelling: str = "auto",
        flow_cali: str = "auto",
        vibration_cali: bool = True,
        layer_inspect: bool = False,
        timelapse: bool = False,
        use_ams: bool = True,
        nozzle_offset_cali: str = "auto",
        nozzle_mapping: str | None = None,
        nozzle_slot_extruders: str | None = None,
    ):
        """Start a print job on the printer.

        The file should already be uploaded to the printer's root directory via FTP.

        Args:
            filename: Name of the uploaded file
            plate_id: Plate number to print (default 1)
            ams_mapping: List of tray IDs for each filament slot in the 3MF.
                         Global tray ID = (ams_id * 4) + slot_id, external = 254
            timelapse: Record timelapse video
            bed_levelling: Bed levelling — tri-state "off"/"on"/"auto" (auto skips
                if the bed was levelled recently, matching BambuStudio).
            flow_cali: Flow/pressure advance calibration — "off"/"on"/"auto".
            vibration_cali: Vibration compensation calibration
            layer_inspect: First layer AI inspection
            use_ams: Use AMS for automatic filament changes
            nozzle_offset_cali: Nozzle offset calibration — "off"/"on"/"auto"
                (dual-nozzle printers only — silently ignored on single-nozzle).
            nozzle_mapping: Opaque JSON string captured from BambuStudio's
                project_file for H2C rack-swap (O1C2) (#1780). When non-null
                AND the printer is dual-nozzle, parsed and injected as the
                `nozzle_mapping` array on the dispatched project_file so the
                firmware honours the user's slicer pick instead of falling
                back to "last matching nozzle" auto-pick. Silently ignored
                on single-nozzle printers.
            nozzle_slot_extruders: Opaque JSON string of per-filament-slot
                MQTT extruder indices, derived from the 3MF when no
                BambuStudio capture exists (#2800). Consulted only on
                nozzle-rack models (H2C) and only when `nozzle_mapping` did
                not already supply one; resolved here into physical rack
                positions using the live `device.nozzle` state. When it
                cannot be resolved the field is omitted and the firmware
                picks, as it did before this existed.

        Returns True when the start command was published, False otherwise
        (not connected, or the printer is already busy — see the run-state
        guard below).
        """
        # Never dispatch project_file to a printer that is not idle (#2598).
        # This is the single publish choke point for every dispatch path — the
        # queue scheduler, a manual start, a webhook, and a Virtual-Printer
        # forwarded job all funnel through here — so one guard covers them all.
        # The firmware rejects a start while busy with 0500_4004 ("Device is
        # busy and cannot start a new task"), and on an A1 mini that error
        # cancels the RUNNING job (#2598). IDLE / FINISH / FAILED are valid
        # start targets; only the active-print states are refused. (A
        # transport-level QoS-1 replay on reconnect would bypass this guard,
        # but the dispatch/watchdog reconnect path hard-resets the client with a
        # fresh client_id, so paho has no inflight project_file to replay there.)
        if self.state.state in _ACTIVE_PRINT_STATES:
            logger.warning(
                "[%s] start_print refused: printer busy (gcode_state=%s) — not publishing project_file for %s",
                self.serial_number,
                self.state.state,
                filename,
            )
            return False

        if self._client and self.state.connected:
            # Bambu print command format — matches Bambu Studio's format.
            # The calibration/leveling fields (timelapse, bed_leveling,
            # flow_cali, vibration_cali, layer_inspect) are JSON booleans for
            # every model. An earlier revision integer-encoded them for the H2
            # family (H2D/H2S/H2C/X2D) on the belief that H2 firmware required
            # 0/1 — but a BambuStudio request-topic capture from a real H2D
            # sends plain booleans, and the integer encoding made the H2S
            # silently skip flow-dynamics calibration (#1478). use_ams is the
            # one field that genuinely must stay boolean: H2D Pro firmware
            # reads an integer use_ams as a nozzle index (1 = deputy), which is
            # what actually caused the wrong-extruder routing behind #1386.
            # Dual-nozzle routing for external spool (254 = deputy/left,
            # 255 = main/right) and the use_ams=False fallback. H2S is in the
            # H2 firmware family but is single-nozzle, despite sharing serial
            # prefix "094" with H2D. Prefer runtime detection from
            # device.extruder.info (set in _handle_push_status); fall back to
            # model name for the brief window after connect before push data
            # arrives. _is_dual_nozzle only ever flips False→True, so it's safe
            # as the primary signal.
            from backend.app.utils.printer_models import is_dual_nozzle_model, is_nozzle_rack_model

            is_dual_nozzle = self._is_dual_nozzle or is_dual_nozzle_model(self.model)

            # Build ams_mapping2 from ams_mapping (detailed format with ams_id/slot_id)
            ams_mapping2 = []
            # BambuStudio converts virtual tray IDs (254/255) to -1 in the flat
            # ams_mapping and relies on ams_mapping2 for external spool details.
            # Passing raw 254/255 in the flat array causes H2D firmware to fail
            # with 0700_8012 "Failed to get AMS mapping table".
            flat_ams_mapping = []
            if ams_mapping is not None:
                for tray_id in ams_mapping:
                    # Ensure tray_id is an integer (may be string from JSON)
                    tray_id = int(tray_id) if tray_id is not None else -1
                    if tray_id == -1:
                        # Unmapped filament slot
                        flat_ams_mapping.append(-1)
                        ams_mapping2.append({"ams_id": 255, "slot_id": 255})
                    elif tray_id >= 254:
                        # External/virtual spool. BambuStudio convention:
                        #   255 = VIRTUAL_TRAY_MAIN_ID (main/right nozzle)
                        #   254 = VIRTUAL_TRAY_DEPUTY_ID (deputy/left nozzle)
                        # Flat mapping must use -1 (firmware doesn't accept raw 254/255).
                        # Single-nozzle printers (X1C, P1S, A1, etc.) report tray_now=254
                        # for external spool, but BambuStudio always sends ams_id=255
                        # (VIRTUAL_TRAY_MAIN_ID) in ams_mapping2. Sending 254 causes the
                        # firmware to target AMS tray 0 instead of external spool, leading
                        # to 07FF_8012 "Failed to get AMS mapping table" or stuck prints.
                        # Only H2D dual-nozzle printers use 254 (deputy/left nozzle).
                        flat_ams_mapping.append(-1)
                        ext_ams_id = tray_id if is_dual_nozzle else 255
                        ams_mapping2.append({"ams_id": ext_ams_id, "slot_id": 0})
                    elif tray_id >= 128:
                        # AMS-HT: global tray ID IS the ams_id (single tray per unit)
                        flat_ams_mapping.append(tray_id)
                        ams_mapping2.append({"ams_id": tray_id, "slot_id": 0})
                    elif (_a2l := a2l_lite_wire_ids(tray_id // 4, tray_id)) is not None:
                        # A2L AMS-Lite (normalised global 24-27): flat mapping is the
                        # LOCAL slot 0-3 and ams_mapping2 carries {ams_id:16, slot_id:0-3}
                        # — both CONFIRMED against the firmware's own mapping
                        # (flat [1], ams_mapping2 {ams_id:16, slot_id:1}).
                        _wire_ams, _wire_slot, _ = _a2l
                        flat_ams_mapping.append(_wire_slot)
                        ams_mapping2.append({"ams_id": _wire_ams, "slot_id": _wire_slot})
                    else:
                        # Regular AMS tray: Global tray ID = (ams_id * 4) + slot_id
                        ams_id = tray_id // 4
                        slot_id = tray_id % 4
                        flat_ams_mapping.append(tray_id)
                        ams_mapping2.append({"ams_id": ams_id, "slot_id": slot_id})

            # Reconcile use_ams against the resolved ams_mapping for single-nozzle
            # printers — the mapping is authoritative about whether this print
            # actually feeds from the AMS. Skip for dual-nozzle printers, where
            # use_ams encodes nozzle routing rather than an AMS on/off flag.
            # H2S falls through here now (#1386): it is single-nozzle and was
            # hitting the dual-nozzle bypass, which caused 07FF_8012 when printing
            # without an AMS attached.
            #
            # Two symmetric corrections:
            #
            # (a) A mapping that resolves a *real* AMS tray (0-253) forces
            #     use_ams=True even if it arrived False. A print sent to a Virtual
            #     Printer is sliced against the VP, which advertises no AMS, so the
            #     slicer sends use_ams=false and that gets stamped on the queue item
            #     — but at dispatch the scheduler colour-matches a real printer and
            #     resolves a real AMS slot. Without this, the stale False reaches the
            #     printer, which ignores the mapped slot and aborts at layer 0 on the
            #     empty external spool ("not enough filament"). Diagnosed by
            #     @Sawtaytoes (#2595, PR #2596).
            #
            # (b) Only an *explicit* external/virtual spool (254/255) may downgrade
            #     to use_ams=False. P1S/P1P with no AMS rejects use_ams=True with
            #     "Failed to get AMS mapping table". An unresolved slot (-1) does
            #     NEITHER: it means the mapping was never resolved — e.g. a frontend
            #     status-load race that persisted [-1] (#2589) — and treating it as
            #     external silently started the print against an empty feed. A genuine
            #     external selection is >=254; unresolved is -1; a loaded tray is
            #     0-253. Keeping them distinct means an unresolved mapping fails loudly
            #     (or is recomputed upstream) instead of silently going external, and
            #     never gets force-enabled by (a) either.
            if ams_mapping and not is_dual_nozzle:
                has_real_tray = any(t is not None and 0 <= int(t) <= 253 for t in ams_mapping)
                all_external = all(t is None or int(t) >= 254 for t in ams_mapping)
                if has_real_tray and not use_ams:
                    use_ams = True
                    logger.info(
                        "[%s] AMS mapping resolved a real slot — setting use_ams=True (#2595)",
                        self.serial_number,
                    )
                elif use_ams and all_external:
                    use_ams = False
                    logger.info(
                        "[%s] All filament slots use external spool — setting use_ams=False",
                        self.serial_number,
                    )

            # Unique per-submission identity fields. Hardcoded "0" values caused
            # third-party MQTT observers (OctoEverywhere, etc.) to see reprints as
            # continuations of the same job: the printer reuses gcode_start_time
            # from the prior print with task_id=0, so observers latch onto a stale
            # timestamp and report compounding durations on repeat replays (#1011).
            # BambuStudio mints fresh IDs per submission; matching that behavior
            # makes the printer emit a clean state-transition for each job.
            # md5 is left empty — firmware historically accepts "" as "skip
            # validation" (unlike Studio, we don't have the file's real md5 here
            # without re-reading the upload, and sending a synthetic wrong digest
            # risks activation of md5 verification on some firmwares).
            # Cap at signed int32 max: P1S firmware (01.10.00.00) clamps oversized
            # task identity fields to 2**31-1, so raw epoch-ms (13 digits, ~1.7e12)
            # overflows and every submission ends up with the same task_id from
            # the printer's perspective — the printer then treats a fresh dispatch
            # as a continuation of the last FAILED job and never leaves IDLE (#1042).
            # Modulo keeps uniqueness within a ~24-day wrap window; `or 1` guards
            # the (astronomically unlikely) zero case since task_id=0 is rejected.
            submission_id = str(int(time.time() * 1000) % 2_147_483_647 or 1)
            # Remember it so on_print_start can persist a restart-stable id on
            # the archive even before the printer echoes subtask_id back (#1485).
            self.last_dispatch_subtask_id = submission_id

            # Tri-state calibration options → BambuStudio's getValueInt encoding:
            # off=0 (never), on=1 (force every print), auto=2 (printer runs it
            # only if it wasn't done recently). The paired bool field is true
            # only for the explicit "on" state — for "auto" the bool is false and
            # the int carries the intent, exactly as BambuStudio's SelectMachine
            # sends it. Unknown values fall back to auto.
            _tristate_wire = {"off": 0, "on": 1, "auto": 2}
            bed_level_int = _tristate_wire.get(bed_levelling, 2)
            flow_cali_int = _tristate_wire.get(flow_cali, 2)
            nozzle_cali_int = _tristate_wire.get(nozzle_offset_cali, 2)

            command = {
                "print": {
                    "sequence_id": "20000",
                    "command": "project_file",
                    "param": f"Metadata/plate_{plate_id}.gcode",
                    "url": f"ftp://{filename}",
                    "file": filename,
                    "md5": "",
                    "bed_type": "auto",
                    "timelapse": timelapse,
                    # bed_leveling stays a JSON bool (true only for "on") and
                    # auto_bed_leveling carries the tri-state int — the exact
                    # two-field shape BambuStudio sends. The int must stay a plain
                    # number, never quoted (#1478 boolean-family concern applies to
                    # the *_cali bools, not these companion ints).
                    "bed_leveling": bed_levelling == "on",
                    "auto_bed_leveling": bed_level_int,
                    "flow_cali": flow_cali == "on",
                    "vibration_cali": vibration_cali,
                    "layer_inspect": layer_inspect,
                    "use_ams": use_ams,
                    # No "cfg": it is the printer's device-config bitmask
                    # (auto-refill, detect-on-insert, chamber light, ...), not a
                    # per-job field — BambuStudio's PrintParams has no such
                    # member. We used to send "0"; firmware ignores it, but it
                    # comes straight back in the project_file ack (#3040).
                    # extrude_cali_flag gates flow-dynamics calibration:
                    # 0 = never, 1 = force every print, 2 = auto (run only if the
                    # filament wasn't calibrated recently). #1721 saw stage 8
                    # ("Calibrating dynamic flow") still queued when we send 2 —
                    # that is exactly the auto contract (the printer queues the
                    # stage and skips it at runtime if recent), not a bug, so 2 is
                    # the right wire value for "auto". off/on remain 0/1.
                    "extrude_cali_flag": flow_cali_int,
                    "extrude_cali_manual_mode": 0,
                    # 0 = never, 1 = force, 2 = auto (skip if recent). #1721 saw
                    # stage 39 ("Nozzle offset calibration") still queued on 2 —
                    # again the auto contract, not a failure to suppress.
                    # BambuStudio exposes the toggle only for dual-nozzle
                    # (H2D/H2D Pro/H2C/X2D); single-nozzle prints resolve to 0 so
                    # firmware never runs a calibration the head doesn't support.
                    "nozzle_offset_cali": nozzle_cali_int if is_dual_nozzle else 0,
                    "subtask_name": filename.replace(".3mf", "").replace(".gcode", ""),
                    "profile_id": "0",
                    "project_id": submission_id,
                    "subtask_id": submission_id,
                    "task_id": submission_id,
                }
            }

            # P2S-specific parameter adjustments
            # P2S printer doesn't support vibration calibration like X1/P1 series
            if self.model and self.model.upper().strip() in ("P2S", "N7"):
                command["print"]["vibration_cali"] = False
                logger.debug("[%s] P2S detected: disabling vibration_cali", self.serial_number)

            # Add AMS mapping if provided
            if ams_mapping is not None:
                command["print"]["ams_mapping"] = flat_ams_mapping
                command["print"]["ams_mapping2"] = ams_mapping2

            # H2C dual-nozzle-rack slicer-pick preservation (#1780).
            # `nozzle_mapping` carries per-filament physical nozzle position
            # IDs (`list[int]`), JSON-string-encoded when it leaves the queue
            # item; parse here so the wire ships an array, matching
            # BambuStudio's project_file shape. Gate by `is_dual_nozzle`
            # defensively — single-nozzle firmwares would ignore the field
            # but we err on the side of not emitting unrecognised fields. A
            # parse failure is logged but never blocks the dispatch — the
            # firmware will fall back to its auto-pick path, which is the
            # pre-fix behaviour.
            if is_dual_nozzle and nozzle_mapping:
                try:
                    command["print"]["nozzle_mapping"] = json.loads(nozzle_mapping)
                except json.JSONDecodeError:
                    logger.warning(
                        "[%s] Invalid nozzle_mapping JSON on dispatch, omitting from "
                        "project_file (firmware will auto-pick): %r",
                        self.serial_number,
                        nozzle_mapping,
                    )

            # Nozzle-rack fallback (#2800). Only consulted when BambuStudio
            # never saw the job, so it can never override a real capture. The
            # queue stores extruder indices per filament slot; the physical
            # rack position they resolve to is only knowable here, because the
            # mounted hotend can change between queueing and dispatch.
            if is_nozzle_rack_model(self.model) and nozzle_slot_extruders and "nozzle_mapping" not in command["print"]:
                try:
                    slot_extruders = json.loads(nozzle_slot_extruders)
                except (json.JSONDecodeError, TypeError):
                    # TypeError covers a caller handing us the list itself
                    # rather than its JSON — the field is opaque by contract,
                    # and a print must not die over the difference.
                    slot_extruders = None
                    logger.warning(
                        "[%s] Invalid nozzle_slot_extruders JSON on dispatch, "
                        "omitting nozzle_mapping (firmware will auto-pick): %r",
                        self.serial_number,
                        nozzle_slot_extruders,
                    )

                if isinstance(slot_extruders, list):
                    rack_nozzle_id = (
                        self.state.nozzle_rack_tar_id
                        if self.state.nozzle_rack_tar_id in _RACK_NOZZLE_IDS
                        else self.state.nozzle_rack_src_id
                    )
                    resolved = resolve_rack_nozzle_mapping(slot_extruders, rack_nozzle_id)
                    if resolved is None:
                        logger.info(
                            "[%s] Nozzle rack slots %s not resolvable (tar_id=%s src_id=%s); "
                            "omitting nozzle_mapping so the firmware picks",
                            self.serial_number,
                            slot_extruders,
                            self.state.nozzle_rack_tar_id,
                            self.state.nozzle_rack_src_id,
                        )
                    else:
                        logger.info(
                            "[%s] Nozzle rack mapping: slots=%s rack_id=%s -> %s",
                            self.serial_number,
                            slot_extruders,
                            rack_nozzle_id,
                            resolved,
                        )
                        command["print"]["nozzle_mapping"] = resolved

            logger.info("[%s] Sending print command: %s", self.serial_number, json.dumps(command))
            # Remember this dispatch so its echo on the topic is recognised as
            # ours rather than logged as a slicer's.
            self._own_project_file_key = self._project_file_key(command["print"])
            self._client.publish(self.topic_publish, json.dumps(command), qos=1)
            # Record what we dispatched so /cover can pick the right plate
            # thumbnail even when the printer's gcode_file echo is just the
            # 3MF filename without a plate path (#1166). Match the same
            # subtask_name shape we send so the comparison in the cover route
            # works against state.subtask_name reflected back via MQTT.
            self.state.dispatched_plate_id = plate_id
            self.state.dispatched_subtask = command["print"]["subtask_name"]
            return True
        else:
            # Log why we couldn't send the command
            if not self._client:
                logger.error("[%s] Cannot start print: MQTT client not initialized", self.serial_number)
            elif not self.state.connected:
                logger.error(
                    f"[{self.serial_number}] Cannot start print: Printer not connected (client exists but disconnected). "
                    f"Connection state: {self.state.connected}, Last message: {self._last_message_time}"
                )
            return False

    def stop_print(self) -> bool:
        """Stop the current print job."""
        if self._client and self.state.connected:
            command = {"print": {"command": "stop", "sequence_id": "0"}}
            self._client.publish(self.topic_publish, json.dumps(command), qos=1)
            logger.info("[%s] Sent stop print command", self.serial_number)
            return True
        return False

    def set_xcam_option(
        self, module_name: str, enabled: bool, print_halt: bool = True, sensitivity: str = "medium"
    ) -> bool:
        """Set an xcam (AI detection) option on the printer.

        Args:
            module_name: The xcam module to control (e.g., "spaghetti_detector",
                        "first_layer_inspector", "printing_monitor", "buildplate_marker_detector")
            enabled: Whether to enable or disable the feature
            print_halt: Whether to halt print on detection (only applies to some detectors)
            sensitivity: Sensitivity level ("low", "medium", "high", or "never_halt")

        Returns:
            True if command was sent, False if not connected
        """
        if not self._client or not self.state.connected:
            return False

        # auto_recovery_step_loss uses a different command format (print.print_option)
        if module_name == "auto_recovery_step_loss":
            return self._set_print_option("auto_recovery", enabled)

        self._sequence_id += 1

        # Build the xcam control command (exact OrcaSlicer format)
        # Key findings from OrcaSlicer source:
        # - Uses "xcam" wrapper (not "print")
        # - print_halt is ALWAYS true (legacy protocol requirement)
        # - Both "control" and "enable" are set to the same value
        # - halt_print_sensitivity controls actual halt behavior
        command = {
            "xcam": {
                "command": "xcam_control_set",
                "sequence_id": str(self._sequence_id),
                "module_name": module_name,
                "control": enabled,
                "enable": enabled,  # old protocol compatibility
                "print_halt": True,  # ALWAYS true per OrcaSlicer
            }
        }

        # Only add sensitivity if not "never_halt"
        # OrcaSlicer uses halt_print_sensitivity for ALL detectors
        # The module_name field determines which detector's sensitivity is being set
        if sensitivity and sensitivity != "never_halt":
            command["xcam"]["halt_print_sensitivity"] = sensitivity

        command_json = json.dumps(command)
        self._client.publish(self.topic_publish, command_json, qos=1)
        logger.debug(
            "[%s] Set xcam option: %s=%s, sensitivity=%s", self.serial_number, module_name, enabled, sensitivity
        )
        logger.debug("[%s] MQTT command sent: %s", self.serial_number, command_json)

        # OrcaSlicer pattern: Set hold timer to ignore incoming data for 3 seconds
        # This prevents stale MQTT data from immediately overwriting our change
        self._xcam_hold_start[module_name] = time.time()

        # Update local state immediately for responsive UI
        # NOTE: Spaghetti and Pileup sensitivities are linked in firmware
        # When spaghetti_detector sensitivity is changed, pileup also changes
        if module_name == "spaghetti_detector":
            self.state.print_options.spaghetti_detector = enabled
            self.state.print_options.print_halt = print_halt
            if sensitivity and sensitivity != "never_halt":
                # spaghetti_detector controls BOTH spaghetti and pileup sensitivities
                self.state.print_options.halt_print_sensitivity = sensitivity
                self.state.print_options.pileup_sensitivity = sensitivity
                self._xcam_hold_start["halt_print_sensitivity"] = time.time()
                self._xcam_hold_start["pileup_sensitivity"] = time.time()
        elif module_name == "first_layer_inspector":
            self.state.print_options.first_layer_inspector = enabled
        elif module_name == "printing_monitor":
            self.state.print_options.printing_monitor = enabled
        elif module_name == "buildplate_marker_detector":
            self.state.print_options.buildplate_marker_detector = enabled
        elif module_name == "allow_skip_parts":
            self.state.print_options.allow_skip_parts = enabled
        elif module_name == "pileup_detector":
            self.state.print_options.pileup_detector = enabled
            # Pileup sensitivity is linked to spaghetti - both are set via spaghetti_detector
        elif module_name == "clump_detector":
            self.state.print_options.nozzle_clumping_detector = enabled
            if sensitivity and sensitivity != "never_halt":
                self.state.print_options.nozzle_clumping_sensitivity = sensitivity
                self._xcam_hold_start["nozzle_clumping_sensitivity"] = time.time()
        elif module_name == "airprint_detector":
            self.state.print_options.airprint_detector = enabled
            if sensitivity and sensitivity != "never_halt":
                self.state.print_options.airprint_sensitivity = sensitivity
                self._xcam_hold_start["airprint_sensitivity"] = time.time()
        elif module_name == "auto_recovery_step_loss":
            self.state.print_options.auto_recovery_step_loss = enabled

        return True

    def _set_print_option(self, option_name: str, enabled: bool) -> bool:
        """Set a print option using the print.print_option command.

        This is different from xcam_control_set and is used for options like:
        - auto_recovery
        - air_print_detect
        - filament_tangle_detect
        - nozzle_blob_detect
        - sound_enable

        Args:
            option_name: The option to control (e.g., "auto_recovery")
            enabled: Whether to enable or disable the option

        Returns:
            True if command was sent, False if not connected
        """
        if not self._client or not self.state.connected:
            return False

        self._sequence_id += 1

        command = {
            "print": {
                "command": "print_option",
                "sequence_id": str(self._sequence_id),
                option_name: enabled,
            }
        }

        command_json = json.dumps(command)
        self._client.publish(self.topic_publish, command_json, qos=1)
        logger.debug("[%s] Set print option: %s=%s", self.serial_number, option_name, enabled)

        # Set hold timer
        hold_key = f"print_option_{option_name}"
        self._xcam_hold_start[hold_key] = time.time()

        # Update local state immediately
        if option_name == "auto_recovery":
            self.state.print_options.auto_recovery_step_loss = enabled
        elif option_name == "auto_switch_filament":
            self.state.ams_filament_backup = enabled

        return True

    def set_ams_filament_backup(self, enabled: bool) -> bool:
        """Toggle AMS Filament Backup (a.k.a. auto-switch / auto-refill).

        Mirrors BambuStudio's "AMS Filament Backup" checkbox. Verified payload
        shape from H2D capture 2026-06-20.
        """
        return self._set_print_option("auto_switch_filament", enabled)

    def start_calibration(
        self,
        bed_leveling: bool = False,
        vibration: bool = False,
        motor_noise: bool = False,
        nozzle_offset: bool = False,
        high_temp_heatbed: bool = False,
    ) -> bool:
        """Start printer calibration with selected options.

        Args:
            bed_leveling: Run bed leveling calibration
            vibration: Run vibration compensation calibration
            motor_noise: Run motor noise cancellation calibration
            nozzle_offset: Run nozzle offset calibration (dual nozzle printers)
            high_temp_heatbed: Run high-temperature heatbed calibration

        Returns:
            True if command was sent, False if not connected
        """
        if not self._client or not self.state.connected:
            return False

        # Build calibration bitmask based on OrcaSlicer DeviceManager.cpp
        # Bit 0: xcam_cali (not exposed in UI)
        # Bit 1: bed_leveling
        # Bit 2: vibration
        # Bit 3: motor_noise
        # Bit 4: nozzle_cali
        # Bit 5: bed_cali (high-temp heatbed)
        # Bit 6: clumppos_cali (not exposed in UI)
        option = 0
        if bed_leveling:
            option |= 1 << 1
        if vibration:
            option |= 1 << 2
        if motor_noise:
            option |= 1 << 3
        if nozzle_offset:
            option |= 1 << 4
        if high_temp_heatbed:
            option |= 1 << 5

        if option == 0:
            logger.warning("[%s] No calibration options selected", self.serial_number)
            return False

        self._sequence_id += 1

        command = {
            "print": {
                "command": "calibration",
                "sequence_id": str(self._sequence_id),
                "option": option,
            }
        }

        command_json = json.dumps(command)
        self._client.publish(self.topic_publish, command_json, qos=1)
        logger.info(
            f"[{self.serial_number}] Starting calibration: "
            f"bed_leveling={bed_leveling}, vibration={vibration}, "
            f"motor_noise={motor_noise}, nozzle_offset={nozzle_offset}, "
            f"high_temp_heatbed={high_temp_heatbed} (option={option})"
        )

        return True

    def send_drying_command(
        self, ams_id: int, temp: int, duration: int, mode: int = 1, filament: str = "", rotate_tray: bool = False
    ):
        """Send AMS drying start/stop command.

        Args:
            ams_id: AMS unit ID (0-3 for AMS 2 Pro, 128-135 for AMS-HT)
            temp: Target drying temperature (45-65 for AMS 2 Pro, 45-85 for AMS-HT)
            duration: Drying duration in hours
            mode: 1=start, 0=stop
            filament: Filament type string (e.g. "PLA", "PETG")
            rotate_tray: Whether to rotate the spool during drying for even heat
        """
        if not self._client:
            return False
        self._sequence_id += 1
        # A2L AMS-Lite: normalised id 6 -> physical 16 on the wire (the Lite does
        # not actually support drying, but keep the translation consistent). The
        # _drying_targets dict below stays keyed by the normalised id so the
        # on_drying_complete callback matches the telemetry.
        wire_ams_id = a2l_lite_wire_ids(ams_id, 0)[0] if ams_id == A2L_LITE_NORMALIZED_AMS_ID else ams_id
        command = {
            "print": {
                "sequence_id": str(self._sequence_id),
                "command": "ams_filament_drying",
                "ams_id": wire_ams_id,
                "temp": temp,
                "cooling_temp": 20 if mode == 1 else 0,
                "duration": duration,
                "humidity": 0,
                "mode": mode,
                "rotate_tray": rotate_tray,
                "filament": filament,
                "close_power_conflict": False,
            }
        }
        # Log the full wire JSON at INFO so support bundles capture exactly
        # what we sent — needed to diagnose silent rejections (#1447) where
        # the printer ACKs the command but never starts/stops drying.
        # Paired with the ams_filament_drying response-payload INFO log so
        # both halves of the conversation land in the bundle by default.
        wire_json = json.dumps(command)
        self._client.publish(self.topic_publish, wire_json, qos=1)
        logger.info(
            "[%s] Sent ams_filament_drying: %s",
            self.serial_number,
            wire_json,
        )
        # Track the active-cycle target so the badge can show "PETG @ 65°C"
        # while drying. Bambu only echoes dry_time on subsequent pushes.
        # duration_hours is not shown anywhere; it is what lets the cycle-end log
        # say how much of the requested time the firmware actually ran (#2770).
        if mode == 1:
            self._drying_targets[ams_id] = {
                "filament": filament or "",
                "temp": int(temp),
                "duration_hours": int(duration),
            }
            self._drying_stops_sent.discard(ams_id)
            # A start sent while a cycle is still counting down replaces it
            # without dry_time passing through 0; begin a fresh record so the
            # new target and length are the ones reported (#2863).
            self._dry_cycles.pop(ams_id, None)
        else:
            self._drying_targets.pop(ams_id, None)
            # Remember that this cycle's end is ours, so the cycle-end log
            # attributes it to PrintLab instead of to the firmware (#2770). A
            # stop always ends the cycle far short of its duration, which is
            # otherwise indistinguishable from the firmware abandoning it.
            self._drying_stops_sent.add(ams_id)
        return True
