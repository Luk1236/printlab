"""Liest AMS-Meldungen des Druckers: Fächer, Extruder-Belegung, Trocknung und Zuordnungsprüfung.

Ausgelagert aus ``bambu_mqtt.py``; Teil von ``BambuMQTTClient``.
"""

import logging
import time

from backend.app.services.bambu_mapping import (
    A2L_LITE_GLOBAL_BASE,
    A2L_LITE_NORMALIZED_AMS_ID,
    A2L_LITE_PHYSICAL_AMS_ID,
    apply_tray_exist_bits,
)
from backend.app.services.bambu_mqtt_types import (
    _EXTRUDER_SLOT_EMPTY,
    DryingCycleEnd,
    ExtruderSlot,
    FilaSwitchState,
)
from backend.app.utils.ams_drying import ACTIVE_DRY_STATUSES, DRY_COUNTDOWN_STALL_SECONDS
from backend.app.utils.ams_humidity import ams_humidity_percent

logger = logging.getLogger("backend.app.services.bambu_mqtt")

# A drying cycle that runs to term ends with its countdown all but exhausted, so
# the last dry_time we saw before the drop to 0 tells us whether the firmware
# ended the cycle on schedule or aborted it. More than this many minutes still on
# the clock means it was cut short, and the firmware's own reason codes are worth
# capturing at INFO — #2770 aborted a 12-hour cycle 20 minutes in (700 minutes
# left), and the log said only "drying complete", so the report carried no
# evidence of why. The margin absorbs a stale last observation between AMS
# pushes; it is not a judgement about how short "short" is.
_EARLY_DRY_END_MINUTES = 5


class BambuMqttAmsReportMixin:
    """Liest AMS-Meldungen des Druckers: Fächer, Extruder-Belegung, Trocknung und Zuordnungsprüfung."""

    def _apply_ams_version_cache(self, ams_list: list) -> None:
        """Apply cached AMS firmware/SN (from get_version) onto an AMS list in-place.

        get_version may arrive before pushall/AMS status, and AMS unit IDs may be
        strings in MQTT payloads. This helper normalizes IDs and fills missing
        sw_ver/sn fields without overwriting values already present.
        """
        if not ams_list or not isinstance(ams_list, list):
            return
        cache = self._ams_version_cache
        if not cache:
            return
        for unit in ams_list:
            if not isinstance(unit, dict):
                continue
            raw_id = unit.get("id")
            try:
                unit_id = int(raw_id) if raw_id is not None else None
            except (ValueError, TypeError):
                unit_id = None
            if unit_id is None:
                continue
            cached = cache.get(unit_id)
            if not cached:
                continue
            sw_ver = cached.get("sw_ver") or ""
            sn = cached.get("sn") or ""
            if sw_ver and not unit.get("sw_ver"):
                unit["sw_ver"] = sw_ver
            # Only set sn if not already present in AMS data
            if sn and not unit.get("sn") and not unit.get("serial_number"):
                unit["sn"] = sn
            module_type = cached.get("module_type") or ""
            if module_type and not unit.get("module_type"):
                unit["module_type"] = module_type

    @staticmethod
    def _resolve_local_slot_from_mapping(local_slot: int, mapping_raw: list | None) -> int | None:
        """Resolve a local AMS slot ID to a global tray ID using the MQTT mapping field.

        The MQTT mapping field is an array of snow-encoded values:
        each entry = ams_hw_id * 256 + slot_id (65535 = unmapped).

        Finds entries where the local slot matches, then computes the global tray ID.
        Returns the global ID if exactly one AMS matches, or None if ambiguous/unavailable.
        """
        if not isinstance(mapping_raw, list) or not mapping_raw:
            return None

        candidates: set[int] = set()
        for value in mapping_raw:
            if not isinstance(value, int) or value >= 65535:
                continue
            ams_hw_id = value >> 8
            slot = value & 0xFF
            if 0 <= ams_hw_id <= 3 and (slot & 0x03) == local_slot:
                candidates.add(ams_hw_id * 4 + local_slot)
            elif 128 <= ams_hw_id <= 135 and local_slot == 0:
                candidates.add(ams_hw_id)

        if len(candidates) == 1:
            return candidates.pop()
        return None

    def _maybe_trigger_external_spool_change(self):
        """Fire on_ams_change when the external spool (vt_tray) identity changes.

        The AMS change-hash in _handle_ams_data is built only from AMS units, so
        an external-spool-only filament swap would otherwise never re-run the
        inventory reconciliation that unlinks a stale ams_id=255 assignment
        (#2575). The reconciliation reads vt_tray from live status itself, so we
        just need to re-fire the callback with the current merged AMS data.
        """
        import hashlib

        vt_tray = self.state.raw_data.get("vt_tray")
        if not isinstance(vt_tray, list):
            return
        # Identity fields only — deliberately exclude `remain` so a print's
        # steadily-dropping fill percentage doesn't fire on every MQTT push.
        fp_parts = [
            f"{vt.get('id')}:{vt.get('tray_type')}:{vt.get('tray_color')}:"
            f"{vt.get('tag_uid')}:{vt.get('tray_uuid')}:{vt.get('tray_info_idx')}"
            for vt in vt_tray
            if isinstance(vt, dict)
        ]
        vt_hash = hashlib.md5(":".join(fp_parts).encode(), usedforsecurity=False).hexdigest()
        if vt_hash == self._previous_vt_tray_hash:
            return
        self._previous_vt_tray_hash = vt_hash
        if self.on_ams_change:
            logger.debug(
                "[%s] External spool (vt_tray) changed, triggering sync callback",
                self.serial_number,
            )
            self.on_ams_change(self.state.raw_data.get("ams") or [])

    def _normalize_a2l_am_units(self, ams_list) -> None:
        """A2L AMS-Lite normalisation (#a2l-am-unit-16): rewrite the physical unit
        id 16 -> 6 in place, as early as possible, so every downstream reader —
        the merge, apply_tray_exist_bits (bit base 24), the API, usage tracking,
        the DB constraint — sees the normalised id and needs no special-casing.
        ``tray_now`` (local) and the outbound wire are handled separately. Only id
        16 is ever touched, so every other printer/AMS type is untouched. Runs on
        both the dict-wrapped and bare-list AMS shapes.
        """
        if not isinstance(ams_list, list):
            return
        for unit in ams_list:
            if not isinstance(unit, dict):
                continue
            try:
                uid = int(unit.get("id"))
            except (TypeError, ValueError):
                continue
            if uid == A2L_LITE_PHYSICAL_AMS_ID:
                unit["id"] = A2L_LITE_NORMALIZED_AMS_ID
                if not self._has_a2l_am_unit:
                    logger.info(
                        "[%s] A2L AMS-Lite detected (unit id 16) — normalising to id %d",
                        self.serial_number,
                        A2L_LITE_NORMALIZED_AMS_ID,
                    )
                self._has_a2l_am_unit = True

    def _parse_fila_switch(self, data: dict) -> None:
        """Read the Filament Track Switch block out of a print payload — #1162.

        Presence of ``device.fila_switch`` means the accessory is installed. Kept
        separate from the rest of the state update because ``_handle_ams_data``
        needs the answer before it parses the AMS info bits, and that runs first.
        """
        if not isinstance(data.get("device"), dict):
            return
        fs_data = data["device"].get("fila_switch")
        if not isinstance(fs_data, dict):
            return
        in_raw = fs_data.get("in")
        out_raw = fs_data.get("out")
        self.state.fila_switch = FilaSwitchState(
            installed=True,
            in_slots=list(in_raw) if isinstance(in_raw, list) else [],
            out_extruders=list(out_raw) if isinstance(out_raw, list) else [],
            stat=int(fs_data.get("stat", 0) or 0),
            info=int(fs_data.get("info", 0) or 0),
        )

    def _parse_extruder_slots(self, data: dict) -> None:
        """Read which AMS slot each extruder is fed from — ``device.extruder.info``.

        Absent on printers that do not report the block, in which case the
        previous answer is kept rather than cleared: a partial payload carrying
        only temperatures must not look like "both hotends are now empty".
        """
        device = data.get("device")
        if not isinstance(device, dict):
            return
        info = device.get("extruder", {}).get("info") if isinstance(device.get("extruder"), dict) else None
        if not isinstance(info, list) or not info:
            return

        slots: dict[int, ExtruderSlot] = {}
        for entry in info:
            if not isinstance(entry, dict) or "id" not in entry:
                continue
            try:
                ext_id = int(entry["id"])
                snow = int(entry.get("snow", _EXTRUDER_SLOT_EMPTY))
                flags = int(entry.get("info", 0) or 0)
            except (TypeError, ValueError):
                continue
            if snow == _EXTRUDER_SLOT_EMPTY or snow < 0:
                ams_id = slot_id = None
            else:
                ams_id = (snow >> 8) & 0xFF
                slot_id = snow & 0xFF
            slots[ext_id] = ExtruderSlot(
                ams_id=ams_id,
                slot_id=slot_id,
                has_filament=bool(flags & 0b10),
            )

        if slots:
            self.state.extruder_slots = slots

    def _handle_ams_data(self, ams_data):
        """Handle AMS data changes for Spoolman integration.

        This is called when we receive top-level AMS data in MQTT messages.
        It detects changes and triggers the callback for Spoolman sync.
        """
        import hashlib

        # Handle nested ams structure: {"ams": {"ams": [...]}} or {"ams": [...]}
        # Also handle P1S partial updates: {"tray_now": ..., "tray_tar": ...} without "ams" key
        ams_list = None
        if isinstance(ams_data, dict):
            if "ams" in ams_data:
                ams_list = ams_data["ams"]
                self._normalize_a2l_am_units(ams_list)
            # Log all AMS dict fields to debug tray_now for H2D dual-nozzle
            non_list_fields = {k: v for k, v in ams_data.items() if k != "ams"}
            if non_list_fields:
                self._debug_on_change(
                    "ams_dict_fields",
                    non_list_fields,
                    "[%s] AMS dict fields: %s",
                    self.serial_number,
                    non_list_fields,
                )

            # IMPORTANT: Parse ams_status FIRST before tray_now, so we have fresh status
            # when checking if we're in filament change mode for tray_now disambiguation
            if "ams_status" in ams_data:
                raw_ams_status = ams_data["ams_status"]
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
                self._debug_on_change(
                    "ams_status:ams",
                    self.state.ams_status,
                    "[%s] ams_status: %s (main=%s, sub=%s)",
                    self.serial_number,
                    self.state.ams_status,
                    self.state.ams_status_main,
                    self.state.ams_status_sub,
                )

            # Parse tray_tar / tray_pre (RAW). These identify the slot the firmware
            # now expects (tray_tar) and the slot loaded before (tray_pre) — the key
            # signal for a runout PAUSE where AMS Filament Backup has advanced to the
            # next compatible slot (#2587). Stored raw here; globalised at the API
            # boundary because that resolution needs the AMS layout. On H2D/multi-AMS
            # these are local slot numbers (0-3), not global IDs.
            for _tk, _attr in (("tray_tar", "tray_tar"), ("tray_pre", "tray_pre")):
                if _tk in ams_data:
                    _raw = ams_data[_tk]
                    if isinstance(_raw, str):
                        try:
                            _val = int(_raw)
                        except ValueError:
                            _val = 255
                    else:
                        _val = _raw if _raw is not None else 255
                    prev = getattr(self.state, _attr)
                    setattr(self.state, _attr, _val)
                    # Log changes only while paused — the moment the operator cares —
                    # so a healthy print's normal tar churn doesn't spam the log.
                    if _val != prev and _val not in (255, -1) and self.state.state == "PAUSE":
                        logger.info(
                            "[%s] AMS %s changed to %s while paused (expected/previous slot signal, #2587)",
                            self.serial_number,
                            _tk,
                            _val,
                        )

            # Parse tray_now from AMS dict - this is the currently loaded tray global ID
            # Note: tray_tar is also available but on H2D it's just slot number (0-3), not global ID
            if "tray_now" in ams_data:
                raw_tray_now = ams_data["tray_now"]
                # Convert string to int if needed
                if isinstance(raw_tray_now, str):
                    try:
                        parsed_tray_now = int(raw_tray_now)
                    except ValueError:
                        parsed_tray_now = 255
                else:
                    parsed_tray_now = raw_tray_now if raw_tray_now is not None else 255

                # H2D dual-nozzle printers report only slot number (0-3), not global tray ID
                # Use active_extruder + ams_extruder_map to determine which AMS the slot belongs to
                # Single-nozzle printers with multiple AMS (e.g. P2S) also report local slot IDs (#420)
                # — disambiguated below using MQTT mapping field
                ams_map = self.state.ams_extruder_map
                if self._is_dual_nozzle and 0 <= parsed_tray_now <= 3:
                    # First, check if we have a pending target that matches this slot
                    pending_target = self.state.pending_tray_target
                    if pending_target is not None:
                        pending_slot = pending_target % 4
                        if pending_slot == parsed_tray_now:
                            # Slot matches our pending target - use the full global ID
                            logger.debug(
                                f"[{self.serial_number}] H2D tray_now disambiguation: "
                                f"slot {parsed_tray_now} matches pending_tray_target {pending_target} -> using global ID {pending_target}"
                            )
                            self.state.tray_now = pending_target
                            # Clear pending target now that load is confirmed
                            self.state.pending_tray_target = None
                        else:
                            # Slot doesn't match our pending target - something changed, use slot as-is
                            logger.warning(
                                f"[{self.serial_number}] H2D tray_now: slot {parsed_tray_now} doesn't match "
                                f"pending_tray_target {pending_target} (slot {pending_slot}) - using slot as global ID"
                            )
                            self.state.tray_now = parsed_tray_now
                            # Clear pending target since it's stale
                            self.state.pending_tray_target = None
                    else:
                        # No pending target - use h2d_extruder_snow for accurate disambiguation
                        # H2D sends snow field in device.extruder.info with AMS ID in high byte
                        active_ext = self.state.active_extruder  # 0=right, 1=left

                        # Best source: use snow value from device.extruder.info if available
                        snow_tray = self.state.h2d_extruder_snow.get(active_ext)
                        if snow_tray is not None and snow_tray != 255:
                            # snow_tray is already normalized to global ID
                            # Verify the slot matches what we see in tray_now
                            # Regular AMS: slot = global_id % 4; AMS HT (128-135): single slot = 0
                            snow_slot = snow_tray % 4 if snow_tray < 128 else (0 if snow_tray <= 135 else -1)
                            if snow_slot == parsed_tray_now:
                                if self.state.tray_now != snow_tray:
                                    logger.debug(
                                        f"[{self.serial_number}] H2D tray_now from snow: "
                                        f"extruder[{active_ext}] snow={snow_tray} (slot {snow_slot})"
                                    )
                                self.state.tray_now = snow_tray
                            else:
                                # Slot mismatch - snow field may not have updated yet, trust snow
                                logger.debug(
                                    f"[{self.serial_number}] H2D tray_now: ams.tray_now slot {parsed_tray_now} "
                                    f"!= snow slot {snow_slot}, using snow value {snow_tray}"
                                )
                                self.state.tray_now = snow_tray
                        else:
                            # Fallback: snow not available, use ams_extruder_map (less reliable)
                            # Find ALL AMS units on the active extruder
                            ams_on_extruder = []
                            for ams_id_str, ext_id in ams_map.items():
                                if ext_id == active_ext:
                                    try:
                                        ams_on_extruder.append(int(ams_id_str))
                                    except ValueError:
                                        pass  # Skip AMS IDs that aren't valid integers

                            if len(ams_on_extruder) == 1:
                                # Single AMS on this extruder - unambiguous
                                active_ams_id = ams_on_extruder[0]
                                if 128 <= active_ams_id <= 135:
                                    # AMS-HT: single slot per unit, global ID = unit ID
                                    global_tray_id = active_ams_id
                                else:
                                    global_tray_id = active_ams_id * 4 + parsed_tray_now
                                logger.debug(
                                    f"[{self.serial_number}] H2D tray_now fallback: "
                                    f"slot {parsed_tray_now} + single AMS {active_ams_id} -> global ID {global_tray_id}"
                                )
                                self.state.tray_now = global_tray_id
                            elif len(ams_on_extruder) > 1:
                                # Multiple AMS on this extruder - keep current if valid, else try to narrow down
                                current_tray = self.state.tray_now
                                # Determine which AMS unit and slot the current tray belongs to
                                if 0 <= current_tray <= 15:
                                    current_ams = current_tray // 4
                                    current_slot = current_tray % 4
                                elif 128 <= current_tray <= 135:
                                    current_ams = current_tray  # AMS-HT: ID = tray ID
                                    current_slot = 0
                                else:
                                    current_ams = -1
                                    current_slot = -1
                                if current_ams in ams_on_extruder and current_slot == parsed_tray_now:
                                    # Current is valid and matches slot - keep it
                                    logger.debug(
                                        f"[{self.serial_number}] H2D tray_now: multiple AMS {ams_on_extruder}, "
                                        f"keeping current {current_tray} (matches slot {parsed_tray_now})"
                                    )
                                else:
                                    # Filter candidates: AMS-HT (128-135) only valid for slot 0
                                    if parsed_tray_now > 0:
                                        candidates = [a for a in ams_on_extruder if a <= 3]
                                    else:
                                        candidates = ams_on_extruder
                                    if len(candidates) == 1:
                                        cand = candidates[0]
                                        resolved = cand if 128 <= cand <= 135 else cand * 4 + parsed_tray_now
                                        logger.debug(
                                            f"[{self.serial_number}] H2D tray_now: multiple AMS {ams_on_extruder}, "
                                            f"narrowed to AMS {cand} -> global ID {resolved}"
                                        )
                                        self.state.tray_now = resolved
                                    else:
                                        # Genuinely ambiguous - use slot as-is (will be wrong for non-first AMS)
                                        logger.warning(
                                            f"[{self.serial_number}] H2D tray_now: multiple AMS {ams_on_extruder} on extruder {active_ext}, "
                                            f"no snow field, using slot {parsed_tray_now} (may be incorrect)"
                                        )
                                        self.state.tray_now = parsed_tray_now
                            else:
                                # No AMS on this extruder - use slot as-is
                                logger.warning(
                                    f"[{self.serial_number}] H2D tray_now: no AMS on extruder {active_ext}, "
                                    f"using slot {parsed_tray_now}"
                                )
                                self.state.tray_now = parsed_tray_now
                elif not self._is_dual_nozzle and 0 <= parsed_tray_now <= 3:
                    # Single-nozzle printer with tray_now in 0-3 range.
                    # #1822: H2S firmware reports tray_now as the AMS's idle
                    # slot (typically 0) when the active feed is actually the
                    # external spool. X1C / P1S / A1 correctly report 254 in
                    # that case; H2S does not. When the slicer-captured
                    # ams_mapping is all-external (every entry is 254, or -1
                    # when the command carried no ams_mapping2 to resolve it
                    # from, #3166), the print can only be feeding from the
                    # external spool, so promote tray_now to 254. Mixed (e.g. [5, 254]) and
                    # AMS-only mappings are NOT overridden — there's no
                    # evidence the firmware misreports in those cases. Prints
                    # started without a captured mapping (printer-screen start,
                    # or before PrintLab connected) fall through unchanged.
                    captured = self._captured_ams_mapping
                    if captured and all(s in (-1, 254, 255) for s in captured):
                        if self.state.tray_now != 254:
                            logger.debug(
                                f"[{self.serial_number}] tray_now external-spool override (#1822): "
                                f"slot {parsed_tray_now} -> 254 (ams_mapping={captured})"
                            )
                        self.state.tray_now = 254
                    else:
                        # P2S (and possibly other models) with multiple AMS units sends LOCAL slot IDs
                        # in tray_now, not global tray IDs (#420). Use the MQTT mapping field
                        # (snow-encoded) to resolve the correct AMS unit.
                        ams_exist_raw = ams_data.get("ams_exist_bits", "0")
                        try:
                            ams_exist = int(ams_exist_raw, 16) if isinstance(ams_exist_raw, str) else int(ams_exist_raw)
                        except (ValueError, TypeError):
                            ams_exist = 0
                        num_ams = bin(ams_exist).count("1")

                        if self._has_a2l_am_unit and num_ams <= 1:
                            # A2L AMS-Lite (normalised unit 6): the firmware reports
                            # tray_now as a LOCAL 0-3 slot, so globalise to 24+slot —
                            # otherwise usage tracking keys the wrong spool (it would
                            # deduct from AMS 0's slot). Confirmed by capture:
                            # tray_now="2" while printing physical slot 3.
                            self.state.tray_now = A2L_LITE_GLOBAL_BASE + parsed_tray_now
                        elif num_ams > 1:
                            # Multiple AMS on single-nozzle — tray_now is likely a local slot ID.
                            # Cross-reference with MQTT mapping field to find the correct AMS unit.
                            if self._has_a2l_am_unit:
                                # A2L Lite + a regular AMS attached together is out of
                                # scope: the flat mapping ids are unknown for that combo
                                # and could collide with AMS 0. Fall through to the
                                # mapping-based resolve, but warn — a capture is needed.
                                logger.warning(
                                    "[%s] A2L AMS-Lite alongside another AMS unit is unsupported — "
                                    "tray_now resolution may be wrong (needs a mixed-setup capture)",
                                    self.serial_number,
                                )
                            mapping_raw = self.state.raw_data.get("mapping")
                            resolved = self._resolve_local_slot_from_mapping(parsed_tray_now, mapping_raw)
                            if resolved is not None:
                                if resolved != parsed_tray_now:
                                    logger.debug(
                                        f"[{self.serial_number}] Multi-AMS tray_now: "
                                        f"local slot {parsed_tray_now} -> global ID {resolved} (from mapping)"
                                    )
                                self.state.tray_now = resolved
                            else:
                                # No mapping available (not printing, or ambiguous) — use as-is.
                                # This matches the old behavior and is correct for AMS 0.
                                self.state.tray_now = parsed_tray_now
                        else:
                            # Single AMS — local slot 0-3 equals global ID
                            self.state.tray_now = parsed_tray_now
                else:
                    # tray_now > 3 means it's already a global ID, or 255 means unloaded
                    # Note: Do NOT clear pending_tray_target on tray_now=255 here.
                    # During filament change, the printer sends 255 first (unload), then the slot.
                    # We only clear pending_tray_target explicitly in ams_unload_filament().
                    # Trust the printer's reported value.
                    self.state.tray_now = parsed_tray_now

                # Track last valid tray for usage tracking (survives retract → 255 at print end)
                # Valid physical trays: 0-15 (regular AMS), 24-27 (A2L AMS-Lite,
                # normalised unit 6), 128-135 (AMS-HT), 254 (external spool)
                tn = self.state.tray_now
                if (
                    (0 <= tn <= 15)
                    or (A2L_LITE_GLOBAL_BASE <= tn <= A2L_LITE_GLOBAL_BASE + 3)
                    or (128 <= tn <= 135)
                    or tn == 254
                ):
                    # Log tray change for mid-print usage splitting. Gate on the
                    # print-lifecycle flags (`_was_running` set on first RUNNING /
                    # new print, `_completion_triggered` set when on_print_complete
                    # fires) instead of `state in ("RUNNING", "PAUSE")` — P2S
                    # firmware briefly transitions out of RUNNING during AMS
                    # auto-fallback (#957), so a literal-string gate misses the
                    # switch and the usage tracker double-credits at completion.
                    if tn != self.state.last_loaded_tray and self._was_running and not self._completion_triggered:
                        self.state.tray_change_log.append((tn, self.state.layer_num))
                        logger.info(
                            "[%s] Tray change during print: tray=%d at layer=%d",
                            self.serial_number,
                            tn,
                            self.state.layer_num,
                        )
                        if self.on_tray_change:
                            self.on_tray_change(tn, self.state.layer_num)
                    self.state.last_loaded_tray = self.state.tray_now

                self._debug_on_change(
                    "tray_now",
                    self.state.tray_now,
                    "[%s] tray_now updated: %s",
                    self.serial_number,
                    self.state.tray_now,
                )

            # NOTE: ams_status is parsed BEFORE tray_now (see above) to ensure correct
            # state when checking filament change mode for H2D disambiguation

            # P1S/P1P send partial updates without "ams" key - this is valid, not an error
            # We've already processed the status fields above, so just return if no ams list
            if ams_list is None:
                logger.debug("[%s] AMS partial update (no tray data)", self.serial_number)
                return
        elif isinstance(ams_data, list):
            ams_list = ams_data
            self._normalize_a2l_am_units(ams_list)
        else:
            logger.warning("[%s] Unexpected AMS data format: %s", self.serial_number, type(ams_data))
            return

        # Merge AMS data instead of replacing, to handle partial updates
        # During prints, the printer may only send updates for active AMS units
        # We need deep merging at the tray level to preserve fields like tray_sub_brands
        existing_ams = self.state.raw_data.get("ams", [])
        existing_by_id = {ams.get("id"): ams for ams in existing_ams if ams.get("id") is not None}

        # Update existing units with new data, add new units
        for ams_unit in ams_list:
            ams_id = ams_unit.get("id")
            if ams_id is not None:
                existing_unit = existing_by_id.get(ams_id)
                if existing_unit and "tray" in ams_unit:
                    # Deep merge trays to preserve fields from previous updates
                    existing_trays = {t.get("id"): t for t in existing_unit.get("tray", []) if t.get("id") is not None}
                    merged_trays = []
                    for new_tray in ams_unit.get("tray", []):
                        tray_id = new_tray.get("id")
                        if tray_id is not None and tray_id in existing_trays:
                            # Merge: start with existing, update with new non-empty values
                            merged_tray = existing_trays[tray_id].copy()
                            # Detect slot-clearing updates (spool removal):
                            # When tray_type is explicitly empty, clear everything
                            # including RFID data (tag_uid/tray_uuid).
                            slot_clearing = new_tray.get("tray_type") == ""
                            # Some printers (e.g. H2D) only send {id, state} in
                            # incremental updates when a tray is not fully loaded.
                            # state=11 means loaded; other values (9=empty,
                            # 10=spool present but filament not in feeder) indicate
                            # the slot should be cleared.  Without this, old
                            # tray_type/tray_color persist indefinitely (#784).
                            #
                            # BUT this is regular-AMS semantics. An AMS-HT (single-
                            # tray high-temp dry box, id >= 128) reports its loaded
                            # tray as state=9, not 11 — it doesn't feed filament into
                            # a shared buffer the way a 4-slot AMS does. Applying the
                            # `state != 11 → empty` rule to an HT unit wiped a present
                            # spool on every power-on, when the printer sends a partial
                            # {id, state=9} for the HT tray (#2594). Skip the state
                            # heuristic for HT units — a genuine HT spool removal still
                            # clears via the explicit tray_type=="" case above and the
                            # tray_exist_bits cleanup below.
                            try:
                                _is_ht_unit = int(ams_id) >= 128
                            except (TypeError, ValueError):
                                _is_ht_unit = False
                            tray_state = new_tray.get("state")
                            if (
                                tray_state is not None
                                and tray_state != 11
                                and not _is_ht_unit
                                and "tray_type" not in new_tray
                                and merged_tray.get("tray_type")
                            ):
                                logger.info(
                                    "[%s] AMS %s tray %s: state=%s (not loaded) — clearing stale tray data",
                                    self.serial_number,
                                    ams_id,
                                    tray_id,
                                    tray_state,
                                )
                                slot_clearing = True
                                # The incremental update only has {id, state} — inject
                                # empty values for all content fields so the merge loop
                                # below clears the stale data from merged_tray.
                                new_tray.update(
                                    {
                                        "tray_type": "",
                                        "tray_sub_brands": "",
                                        "tray_color": "",
                                        "tray_id_name": "",
                                        "tray_info_idx": "",
                                        "tag_uid": "0000000000000000",
                                        "tray_uuid": "00000000000000000000000000000000",
                                        "remain": 0,
                                        "k": None,
                                        "cali_idx": None,
                                    }
                                )
                            for key, value in new_tray.items():
                                # Fields that should always be updated (even with empty/zero values):
                                # - remain, k, id, cali_idx: status indicators where 0 is valid
                                # - tray_type, tray_sub_brands, tray_info_idx, tray_color,
                                #   tray_id_name: slot content indicators that must be cleared
                                #   when a spool is removed (fixes #147 - old AMS empty slot)
                                # NOTE: tag_uid and tray_uuid are NOT in always_update_fields.
                                # They are only cleared during spool removal (slot_clearing=True).
                                # Periodic AMS updates often include empty RFID fields which
                                # would overwrite valid data from the initial pushall.
                                always_update_fields = (
                                    "remain",
                                    "k",
                                    "id",
                                    "cali_idx",
                                    "tray_type",
                                    "tray_sub_brands",
                                    "tray_info_idx",
                                    "tray_color",
                                    "tray_id_name",
                                )
                                if (
                                    key in always_update_fields
                                    or slot_clearing
                                    or value
                                    not in (
                                        None,
                                        "",
                                        "0000000000000000",
                                        "00000000000000000000000000000000",
                                    )
                                ):
                                    merged_tray[key] = value
                            merged_trays.append(merged_tray)
                        else:
                            merged_trays.append(new_tray)
                    # Update ams_unit with merged trays. Spread existing_unit
                    # FIRST so top-level fields the partial update omits —
                    # dry_time, info (which drives dry_status / dry_sub_status),
                    # humidity, temp — are preserved instead of dropped. The
                    # printer sends tray-bearing partials that carry no drying
                    # fields; without this, dry_time reads as absent → 0 and the
                    # falling-edge detector below fires a false "drying complete"
                    # (#1462). Mirrors the no-tray branch's merge semantics.
                    ams_unit = {**existing_unit, **ams_unit, "tray": merged_trays}
                elif existing_unit:
                    # Partial update without tray data: merge new fields into existing
                    # unit to preserve tray, sn, sw_ver, and other accumulated data.
                    ams_unit = {**existing_unit, **ams_unit}
                existing_by_id[ams_id] = ams_unit

        # Convert back to list, sorted by ID for consistent ordering
        merged_ams = sorted(existing_by_id.values(), key=lambda x: x.get("id", 0))

        # Empty-slot cleanup via tray_exist_bits (#147, #1322, #765, #1365).
        # Shared with the VP bridge cache so the slicer-facing view stays in
        # sync with PrintLab's AMS card (#1726). See the helper's docstring
        # for the full rationale and the printer-shutdown guard.
        if isinstance(ams_data, dict):
            apply_tray_exist_bits(
                merged_ams,
                ams_data.get("tray_exist_bits"),
                power_on_flag=ams_data.get("power_on_flag", True),
                log_label=self.serial_number,
                annotate_exists=True,
            )

        self.state.raw_data["ams"] = merged_ams

        # Apply cached AMS firmware/SN from get_version (handles ordering and id type mismatches)
        self._apply_ams_version_cache(merged_ams)
        # Update timestamp for RFID refresh detection (frontend can detect "new data arrived")
        self.state.last_ams_update = time.time()
        self._debug_on_change(
            "merged_ams",
            (len(ams_list), len(merged_ams)),
            "[%s] Merged AMS data: %s new units, %s total",
            self.serial_number,
            len(ams_list),
            len(merged_ams),
        )

        # Extract ams_extruder_map from each AMS unit's info field
        # BambuStudio DevFilaSystem.cpp parses info as hex string:
        #   type_id    = get_flag_bits(info, 0, 4)   // bits 0-3: AMS type
        #   extruder_id = get_flag_bits(info, 8, 4)  // bits 8-11: extruder assignment
        #   bind_switch_in = get_flag_bits(info, 24, 4)  // bits 24-27: FTS inlet
        # where get_flag_bits uses std::stoull(str, nullptr, 16) — hex parsing.
        # extruder_id: 0=right/main, 1=left/deputy, 0xE=routing is not fixed
        #
        # 0xE does not mean "broken". On a Filament Track Switch machine it is the
        # normal steady state: the AMS is bound to a switch *inlet* rather than to
        # one extruder, and reaches both nozzles through it. Bits 24-27 then name
        # that inlet — 0 = In-B, 1 = In-A (BambuStudio's SwitchPos enum, which is
        # ordered B-then-A). Without an FTS, 0xE really is an uninitialised unit
        # and bits 24-27 carry nothing, which is why the inlet read is gated on
        # the switch being installed.
        #
        # Use merged_ams (not ams_list) to avoid partial MQTT updates overwriting
        # the full map. Merge into existing map to preserve entries from prior updates.

        fts_installed = self.state.fila_switch.installed
        inlet_moves: list[tuple[int, str]] = []
        ams_extruder_map = dict(self.state.ams_extruder_map) if self.state.ams_extruder_map else {}
        ams_switch_inlet = dict(self.state.ams_switch_inlet) if self.state.ams_switch_inlet else {}
        for ams_unit in merged_ams:
            ams_id = ams_unit.get("id")
            info = ams_unit.get("info")
            if ams_id is not None and info is not None:
                try:
                    # info is a hex-encoded string in MQTT JSON (e.g. "10001003")
                    info_val = int(str(info), 16)
                    # Extract 4 bits starting at bit 8 for extruder assignment
                    extruder_id = (info_val >> 8) & 0xF
                    if extruder_id == 0xE:
                        if fts_installed:
                            inlet = {0: "B", 1: "A"}.get((info_val >> 24) & 0xF)
                            if inlet is not None:
                                previous = ams_switch_inlet.get(str(ams_id))
                                ams_switch_inlet[str(ams_id)] = inlet
                                self._debug_on_change(
                                    f"ams_inlet:{ams_id}",
                                    inlet,
                                    "[%s] AMS %s info=0x%s -> FTS inlet %s",
                                    self.serial_number,
                                    ams_id,
                                    info,
                                    inlet,
                                )
                                if previous is not None and previous != inlet:
                                    # Only a genuine move, never the first sighting:
                                    # re-applying K-profiles on every reconnect would
                                    # fight a binding the operator set deliberately.
                                    logger.info(
                                        "[%s] AMS %s moved to FTS inlet %s (was %s)",
                                        self.serial_number,
                                        ams_id,
                                        inlet,
                                        previous,
                                    )
                                    inlet_moves.append((int(ams_id), inlet))
                        continue
                    ams_extruder_map[str(ams_id)] = extruder_id
                    self._debug_on_change(
                        f"ams_info:{ams_id}",
                        (info, extruder_id),
                        "[%s] AMS %s info=0x%s -> extruder %s",
                        self.serial_number,
                        ams_id,
                        info,
                        extruder_id,
                    )
                except (ValueError, TypeError):
                    pass  # Skip AMS units with unparseable info bitmask values
        if ams_extruder_map:
            self.state.raw_data["ams_extruder_map"] = ams_extruder_map
            self.state.ams_extruder_map = ams_extruder_map
            logger.debug("[%s] ams_extruder_map: %s", self.serial_number, ams_extruder_map)
        if ams_switch_inlet:
            self.state.ams_switch_inlet = ams_switch_inlet
        for moved_ams_id, moved_inlet in inlet_moves:
            if self.on_fts_inlet_change:
                self.on_fts_inlet_change(moved_ams_id, moved_inlet)

        # Extract drying status from info hex string and dry_sf_reason per AMS unit
        # BambuStudio DevFilaSystem.cpp parses info bits:
        #   dry_status     = get_flag_bits(info, 4, 4)   // bits 4-7
        #   dry_sub_status = get_flag_bits(info, 22, 4)  // bits 22-25
        for ams_unit in merged_ams:
            info = ams_unit.get("info")
            if info is not None:
                try:
                    info_val = int(str(info), 16)
                    ams_unit["dry_status"] = (info_val >> 4) & 0xF
                    ams_unit["dry_sub_status"] = (info_val >> 22) & 0xF
                except (ValueError, TypeError):
                    pass  # Skip unparseable info values
            # dry_sf_reason is a per-unit array of cannot-dry reason codes
            if "dry_sf_reason" in ams_unit:
                sf_reason = ams_unit["dry_sf_reason"]
                if isinstance(sf_reason, list):
                    ams_unit["dry_sf_reason"] = [
                        int(r) for r in sf_reason if isinstance(r, int) or (isinstance(r, str) and r.isdigit())
                    ]
                else:
                    ams_unit["dry_sf_reason"] = []

        # Persist updated drying fields back to raw_data
        self.state.raw_data["ams"] = merged_ams

        # Detect AMS drying-complete falling edge per-unit (#1349). When an
        # AMS's `dry_time` transitions from >0 to 0 the cycle just finished
        # — fire the callback so smart-plug auto-off-after-drying can run,
        # and drop our cached target-cycle params so the badge stops claiming
        # an active cycle. Works identically for queue-triggered, ambient,
        # and manual drying because we observe the firmware-reported state.
        for ams_unit in merged_ams:
            try:
                ams_id = int(ams_unit.get("id", -1))
            except (TypeError, ValueError):
                continue
            if ams_id < 0:
                continue
            # The firmware phase outranks the stalled-countdown heuristic even
            # on a transient-zero frame, which the completion guard below skips.
            # Clear a previously raised flag before that early continue.
            if ams_unit.get("dry_status") in ACTIVE_DRY_STATUSES:
                ams_unit["dry_countdown_stalled"] = False
            # Only evaluate the edge when this update carries an explicit
            # dry_time. An absent / unparseable value is NOT zero — treating
            # it as 0 lets a tray-only partial fake a drying-complete edge
            # (#1462). Skip without touching the remembered value so the
            # next update that DOES carry dry_time sees the true previous.
            raw_dry_time = ams_unit.get("dry_time")
            if raw_dry_time is None:
                continue
            try:
                current = int(raw_dry_time)
            except (TypeError, ValueError):
                continue
            # A dry_time of 0 only means "finished" when the unit also reports
            # an idle phase. Between the command ack and the countdown settling
            # the firmware publishes a transient 0 while the AMS is still
            # Checking — #2759 caught a 720 → 0 → 719 sequence one minute into a
            # 12-hour cycle. Taking that at face value dropped the cached target
            # (leaving the badge to guess the filament from tray 1, so a PLA
            # cycle read "PETG @ 65°C") and fired on_drying_complete, which
            # schedules smart-plug auto-off. dry_status comes from the same info
            # hex parsed above; when it is absent we let the edge through, so a
            # firmware that never reports one still ends its cycles.
            if current == 0 and ams_unit.get("dry_status") in ACTIVE_DRY_STATUSES:
                # Leave the remembered value alone, exactly as the absent-
                # dry_time skip above does: whichever push ends the cycle for
                # real must still see a non-zero previous.
                logger.debug(
                    "[%s] AMS %d reported dry_time 0 in phase %s — cycle still live, ignoring",
                    self.serial_number,
                    ams_id,
                    ams_unit.get("dry_status"),
                )
                continue
            seen_before = ams_id in self._previous_dry_times
            previous = self._previous_dry_times.get(ams_id, 0)
            self._previous_dry_times[ams_id] = current
            if current > 0:
                cycle = self._dry_cycles.get(ams_id)
                if cycle is None or previous == 0:
                    cycle = {
                        "peak": current,
                        # A rise from an observed 0 is the cycle's first minute.
                        # A first sighting already counting down is not.
                        "start_seen": seen_before,
                        "target": self._drying_targets.get(ams_id),
                    }
                    self._dry_cycles[ams_id] = cycle
                elif current > int(cycle["peak"]):
                    cycle["peak"] = current
            # Stall detection: stamp value CHANGES only — a live countdown
            # decrements once a minute, so repeats of the same value within
            # the minute must not refresh the stamp, and a frame without a
            # dry_time never reaches here (the absent-value skip above).
            now_mono = time.monotonic()
            if current != previous or ams_id not in self._dry_time_changed_at:
                self._dry_time_changed_at[ams_id] = now_mono
            ams_unit["dry_countdown_stalled"] = bool(
                current > 0
                and ams_unit.get("dry_status") not in ACTIVE_DRY_STATUSES
                and now_mono - self._dry_time_changed_at[ams_id] > DRY_COUNTDOWN_STALL_SECONDS
            )
            if previous > 0 and current == 0:
                self._log_drying_cycle_end(ams_id, previous, ams_unit, self._drying_targets.pop(ams_id, None))
                if self.on_drying_complete:
                    self.on_drying_complete(ams_id)
                cycle = self._dry_cycles.pop(ams_id, None) or {"peak": previous, "start_seen": False, "target": None}
                if self.on_drying_cycle_end:
                    self.on_drying_cycle_end(self._drying_cycle_end(ams_id, previous, cycle))

        # Create a hash of relevant AMS data to detect changes.
        # Hash the MERGED state, not the raw incoming ams_list: a removal signalled
        # only by tray_exist_bits (firmware still echoing the old tray_type in the
        # payload, unchanged remain) clears merged_ams via apply_tray_exist_bits
        # above but leaves the raw payload's tracked fields untouched — so a
        # raw-based hash never flips and on_ams_change never fires, leaving the
        # spool_assignment row bound to an emptied slot (#2670). merged_ams also
        # always spans every unit, so a partial single-unit update can't produce a
        # spuriously different hash from a full pushall.
        ams_hash_data = []
        for ams_unit in merged_ams:
            for tray in ams_unit.get("tray", []):
                # Include fields that matter for filament tracking
                ams_hash_data.append(
                    f"{ams_unit.get('id')}:{tray.get('id')}:"
                    f"{tray.get('tray_type')}:{tray.get('tag_uid')}:{tray.get('remain')}"
                )
        ams_hash = hashlib.md5(":".join(ams_hash_data).encode(), usedforsecurity=False).hexdigest()

        # Only trigger callback if AMS data actually changed
        if ams_hash != self._previous_ams_hash:
            self._previous_ams_hash = ams_hash
            if self.on_ams_change:
                logger.debug("[%s] AMS data changed, triggering sync callback", self.serial_number)
                # Pass merged AMS data (not raw ams_list) — partial MQTT updates
                # may lack fields like 'remain' that the merged state preserves
                self.on_ams_change(merged_ams)

        # #2582: read-back check runs on EVERY AMS push, not just hash changes.
        # The change hash keys on tray_type/tag_uid/remain — NOT tray_info_idx
        # or cali_idx — so an assignment that only swaps the filament id on an
        # already-loaded slot would not flip the hash, and gating the check on
        # it would miss exactly the confirmation we are after.
        if self._pending_assignments:
            self._check_assignment_verifications()

    @staticmethod
    def _drying_cycle_end(ams_id: int, remaining: int, cycle: dict[str, object]) -> DryingCycleEnd:
        """Build the cycle-end report from the record kept while it ran."""
        target = cycle.get("target")
        target_temp: int | None = None
        target_hours: int | None = None
        if isinstance(target, dict):
            try:
                target_temp = int(target.get("temp") or 0) or None
                target_hours = int(target.get("duration_hours") or 0) or None
            except (TypeError, ValueError):
                target_temp = target_hours = None
        return DryingCycleEnd(
            ams_id=ams_id,
            remaining_minutes=remaining,
            peak_minutes=max(int(cycle.get("peak") or 0), remaining),
            start_seen=bool(cycle.get("start_seen")),
            target_temp=target_temp,
            target_hours=target_hours,
        )

    def _log_drying_cycle_end(
        self,
        ams_id: int,
        remaining: int,
        ams_unit: dict,
        target: dict[str, object] | None,
    ) -> None:
        """Report a finished drying cycle, with the firmware's reason when it was
        cut short (#2770).

        A cycle that reaches its configured duration needs no explanation and
        keeps the one-line "drying complete" it has always had. One that ends
        with most of its countdown left was ended by somebody, and there are
        only two candidates: a stop PrintLab sent — the print-takes-priority
        stop, or the user's Stop button — which is named as such, or the
        firmware.

        For the firmware case the only account of why lives in fields we already
        parse but have never written down: the ``dry_status`` /
        ``dry_sub_status`` phase from the info hex, the per-unit
        ``dry_sf_reason`` constraint codes, and whatever HMS errors are live at
        that moment. Logging them at INFO puts them in every support bundle by
        default, which is what a report like #2770 needs before its cause can be
        argued about at all.

        The unit's ``temp`` and ``humidity_raw`` at the moment of the end are
        logged for every cycle, early or not, because they are what decides
        whether auto-drying re-arms. Reconstructing them for #2770 meant
        cross-referencing hourly alarm lines against 30-second scheduler debug
        that was switched off at the time; one line here says it outright — a
        cycle ending at 63 degC with the reading still above the threshold is
        the whole shape of the re-arm loop.
        """
        box = f"temp={ams_unit.get('temp')} humidity={ams_humidity_percent(ams_unit)}"
        if ams_id in self._drying_stops_sent:
            self._drying_stops_sent.discard(ams_id)
            logger.info(
                "[%s] AMS %d drying stopped by PrintLab (dry_time %d → 0, %s)",
                self.serial_number,
                ams_id,
                remaining,
                box,
            )
            return

        if remaining <= _EARLY_DRY_END_MINUTES:
            logger.info(
                "[%s] AMS %d drying complete (dry_time %d → 0, %s)",
                self.serial_number,
                ams_id,
                remaining,
                box,
            )
            return

        requested_minutes: int | None = None
        if target is not None:
            try:
                requested_minutes = int(target.get("duration_hours") or 0) * 60 or None
            except (TypeError, ValueError):
                requested_minutes = None

        logger.info(
            "[%s] AMS %d drying ended early — %d of %s minutes still on the clock. "
            "PrintLab sent no stop command, so the firmware ended this cycle: "
            "dry_status=%s dry_sub_status=%s dry_sf_reason=%s hms=%s %s",
            self.serial_number,
            ams_id,
            remaining,
            requested_minutes if requested_minutes is not None else "?",
            ams_unit.get("dry_status"),
            ams_unit.get("dry_sub_status"),
            ams_unit.get("dry_sf_reason") or [],
            [e.full_code for e in self.state.hms_errors] or "none",
            box,
        )

    def register_assignment_verification(
        self,
        ams_id: int,
        tray_id: int,
        tray_info_idx: str,
        tray_color: str,
        cali_idx: int | None,
    ) -> None:
        """Record an assignment we just pushed so subsequent AMS telemetry can
        confirm the tray actually accepted it (#2582).

        Called right after ``ams_set_filament_setting`` + ``extrusion_cali_sel``.
        ``tray_info_idx`` is the primary signal — the slicer/printer echoes the
        accepted filament id back in the per-tray push, so a match means the
        setting landed. ``cali_idx`` (when >= 0) is verified as a secondary
        signal so we can specifically flag "filament loaded but K-profile not
        applied", which is the exact symptom the reporter chased via flow-cal.

        A blank ``tray_info_idx`` means we had nothing resolvable to send, so
        there is nothing to verify and no record is stored.
        """
        want_idx = (tray_info_idx or "").strip().upper()
        if not want_idx:
            return
        self._pending_assignments[(ams_id, tray_id)] = {
            "tray_info_idx": want_idx,
            "tray_color": (tray_color or "").strip().upper(),
            "cali_idx": cali_idx,
            "deadline": time.monotonic() + self.ASSIGNMENT_VERIFY_TIMEOUT,
            "last_seen_idx": None,
        }

    def _find_verify_tray(self, ams_id: int, tray_id: int) -> dict | None:
        """Locate the live tray dict for a pending verification.

        External spools (ams_id 255) live in ``vt_tray`` under global ids
        254/255; regular and HT AMS trays live under ``ams[].tray[]``. HT units
        report a single tray whose id may not equal the logical tray_id, so fall
        back to the sole tray when an id match fails.
        """
        raw = self.state.raw_data or {}
        if ams_id == 255:
            want_ext = 254 + tray_id
            for vt in raw.get("vt_tray", []) or []:
                if isinstance(vt, dict) and str(vt.get("id")) == str(want_ext):
                    return vt
            return None
        for unit in raw.get("ams", []) or []:
            if str(unit.get("id")) != str(ams_id):
                continue
            trays = unit.get("tray", []) or []
            for tray in trays:
                if str(tray.get("id")) == str(tray_id):
                    return tray
            if ams_id >= 128 and len(trays) == 1:
                return trays[0]
            return None
        return None

    def _check_assignment_verifications(self) -> None:
        """Compare each pending assignment against live tray telemetry and fire
        ``on_assignment_verified`` on a match or once the deadline passes.

        Runs on every AMS push. Non-matching-but-still-within-window entries are
        left in place for the next push. The timeout branch only fires when a
        later push arrives after the deadline; if the printer goes silent we
        simply never confirm, which is preferable to inventing a failure.
        """
        now = time.monotonic()
        for key, want in list(self._pending_assignments.items()):
            ams_id, tray_id = key
            tray = self._find_verify_tray(ams_id, tray_id)
            actual_idx = str((tray or {}).get("tray_info_idx") or "").strip().upper()
            if tray is not None and actual_idx:
                want["last_seen_idx"] = actual_idx
            if actual_idx and actual_idx == want["tray_info_idx"]:
                self._pending_assignments.pop(key, None)
                kprofile_applied = True
                want_cali = want.get("cali_idx")
                if want_cali is not None and want_cali >= 0:
                    actual_cali = tray.get("cali_idx")
                    kprofile_applied = actual_cali == want_cali
                self._fire_assignment_verified(
                    ams_id,
                    tray_id,
                    True,
                    {
                        "tray_info_idx": actual_idx,
                        "kprofile_applied": kprofile_applied,
                    },
                )
            elif now >= want["deadline"]:
                self._pending_assignments.pop(key, None)
                self._fire_assignment_verified(
                    ams_id,
                    tray_id,
                    False,
                    {
                        "expected_tray_info_idx": want["tray_info_idx"],
                        "actual_tray_info_idx": want.get("last_seen_idx"),
                        # True when we saw the tray at least once (so the push
                        # channel is alive and the printer really stored a
                        # different/blank id) vs never observing it at all.
                        "saw_tray": want.get("last_seen_idx") is not None,
                    },
                )

    def _fire_assignment_verified(self, ams_id: int, tray_id: int, verified: bool, detail: dict) -> None:
        if verified:
            logger.info(
                "[%s] Assignment verified: AMS%d-T%d now reports %s (kprofile_applied=%s)",
                self.serial_number,
                ams_id,
                tray_id,
                detail.get("tray_info_idx"),
                detail.get("kprofile_applied"),
            )
        else:
            logger.warning(
                "[%s] Assignment NOT confirmed: AMS%d-T%d expected %s, tray shows %s (saw_tray=%s)",
                self.serial_number,
                ams_id,
                tray_id,
                detail.get("expected_tray_info_idx"),
                detail.get("actual_tray_info_idx"),
                detail.get("saw_tray"),
            )
        if self.on_assignment_verified:
            try:
                self.on_assignment_verified(ams_id, tray_id, verified, detail)
            except Exception:
                logger.exception("[%s] on_assignment_verified callback failed", self.serial_number)
