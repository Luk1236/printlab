"""Liest und schreibt die K-Profile (Pressure Advance) des Druckers.

Ausgelagert aus ``bambu_mqtt.py``; Teil von ``BambuMQTTClient``.
"""

import asyncio
import json
import logging
import time

from backend.app.services.bambu_mqtt_types import (
    KProfile,
)

logger = logging.getLogger("backend.app.services.bambu_mqtt")


class BambuMqttKProfileMixin:
    """Liest und schreibt die K-Profile (Pressure Advance) des Druckers."""

    @staticmethod
    def _parse_kprofile_entries(filaments: list, response_nozzle: str | None, log_errors: bool) -> list[KProfile]:
        """Build KProfile objects from an ``extrusion_cali_get`` filaments array.

        The printer reports ``nozzle_diameter`` **only on the response
        envelope** — the per-filament entries carry just setting_id,
        filament_id, name, k_value, n_coef and cali_idx. Defaulting the
        per-entry lookup to "0.4" therefore stamped every profile 0.4mm on
        single-nozzle printers regardless of the installed nozzle (#1748),
        which broke the K-Profiles display and, worse, the cali_idx cascade
        in the inventory/Spoolman assign paths that matches on
        nozzle_diameter. Fall back to the envelope value instead, and only
        to "0.4" when the envelope has none either.

        ``or`` rather than a dict default on purpose: it also covers an entry
        that carries the key with an empty value, and stops ``str()`` turning
        a missing envelope value into the literal "None".
        """
        profiles: list[KProfile] = []
        for i, f in enumerate(filaments):
            if not isinstance(f, dict):
                continue
            try:
                profiles.append(
                    KProfile(
                        # cali_idx is the actual slot/calibration index from the printer
                        slot_id=f.get("cali_idx", i),
                        extruder_id=int(f.get("extruder_id", 0)),
                        nozzle_id=str(f.get("nozzle_id", "")),
                        nozzle_diameter=str(f.get("nozzle_diameter") or response_nozzle or "0.4"),
                        filament_id=str(f.get("filament_id", "")),
                        name=str(f.get("name", "")),
                        k_value=str(f.get("k_value", "0.000000")),
                        n_coef=str(f.get("n_coef", "0.000000")),
                        ams_id=int(f.get("ams_id", 0)),
                        tray_id=int(f.get("tray_id", -1)),
                        setting_id=f.get("setting_id"),
                    )
                )
            except (ValueError, TypeError) as e:
                # Skip malformed entries; the remaining profiles stay usable.
                # Unsolicited broadcasts arrive constantly, so only a response
                # someone is actually waiting on is worth a warning.
                if log_errors:
                    logger.warning("Failed to parse K-profile: %s", e)
                else:
                    logger.debug("Failed to parse K-profile from broadcast: %s", e)
        return profiles

    def _store_kprofiles(self, profiles: list, response_nozzle: str | None) -> None:
        """File one calibration-table response under its nozzle diameter.

        ``response_nozzle`` names the table the printer just sent, so that
        bucket is replaced wholesale and every other one is left alone. When
        the envelope carries no diameter, fall back to the diameters the parsed
        profiles claim for themselves — and if there are none of those either,
        keep what we have rather than dropping a table we cannot attribute.

        ``state.kprofiles`` stays a flat list because that is what its readers
        expect; the three assign paths already filter it by ``nozzle_diameter``
        and were quietly finding nothing whenever the last response happened to
        be for a different nozzle.
        """
        buckets: dict[str, list] = {}
        if response_nozzle:
            buckets[str(response_nozzle)] = list(profiles)
        else:
            for profile in profiles:
                buckets.setdefault(str(profile.nozzle_diameter), []).append(profile)
        if not buckets:
            return
        self._kprofiles_by_nozzle.update(buckets)
        self.state.kprofiles = [
            kp for nozzle in sorted(self._kprofiles_by_nozzle) for kp in self._kprofiles_by_nozzle[nozzle]
        ]

    def _handle_kprofile_response(self, data: dict):
        """Handle K-profile response from printer."""
        response_nozzle = data.get("nozzle_diameter")
        response_seq_id = str(data.get("sequence_id", ""))
        filaments = data.get("filaments", [])

        # Snapshot the map: the asyncio thread adds and removes entries while
        # this MQTT callback thread walks it.
        pending = dict(self._pending_kprofile_requests)
        request = pending.get(response_seq_id)

        if request is None and pending:
            # Firmware that doesn't echo our sequence_id still has to be
            # served, so fall back to the pre-#1748 rule of matching on the
            # nozzle size. Only requests still waiting are eligible, and the
            # sequence_id lookup above has already claimed any response that
            # identifies itself, so this can no longer hand request A's
            # answer to request B when both are in flight.
            request = next(
                (r for r in pending.values() if r["nozzle"] == response_nozzle and r["profiles"] is None),
                None,
            )

        if pending:
            logger.info(
                "[%s] K-profile response: nozzle=%s, seq_id=%s, %d profiles, matched=%s",
                self.serial_number,
                response_nozzle,
                response_seq_id or "?",
                len(filaments),
                request is not None,
            )

        if request is None and pending:
            # A request is outstanding and this isn't its answer. The printer
            # broadcasts extrusion_cali_get unsolicited, so letting this
            # through would replace state.kprofiles with another nozzle's
            # profiles while the caller is still waiting.
            logger.debug(
                "[%s] Ignoring unmatched K-profile response: nozzle=%s, seq_id=%s",
                self.serial_number,
                response_nozzle,
                response_seq_id or "?",
            )
            return

        profiles = self._parse_kprofile_entries(filaments, response_nozzle, log_errors=request is not None)
        self._store_kprofiles(profiles, response_nozzle)

        if request is None:
            # Unsolicited broadcast with nothing in flight: state is refreshed,
            # nobody to wake. Worth a line — this is the printer answering
            # somebody else (BambuStudio queries the same report topic), and
            # until it was bucketed by nozzle it was also the quietest way for
            # the AMS card's K values to change underneath us.
            logger.debug(
                "[%s] Adopted unsolicited K-profile table: nozzle=%s, %d profiles",
                self.serial_number,
                response_nozzle or "?",
                len(profiles),
            )
            return

        logger.info("[%s] Got %s K-profiles for nozzle=%s", self.serial_number, len(profiles), response_nozzle)
        request["profiles"] = profiles

        # Signal the waiter. Use the thread-safe path since MQTT callbacks run
        # in a different thread than the event loop.
        event = request["event"]
        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(event.set)
        else:
            # Fallback for when loop is not available
            event.set()

    async def get_kprofiles(
        self, nozzle_diameter: str = "0.4", timeout: float = 5.0, max_retries: int = 3
    ) -> list[KProfile]:
        """Request K-profiles from the printer with retry logic.

        Bambu printers sometimes ignore the first K-profile request, so we
        implement retry logic to ensure reliable retrieval.

        Args:
            nozzle_diameter: Filter by nozzle diameter (e.g., "0.4")
            timeout: Timeout in seconds to wait for each response attempt
            max_retries: Maximum number of retry attempts

        Returns:
            List of KProfile objects
        """
        if not self._client or not self.state.connected:
            logger.warning("[%s] Cannot get K-profiles: not connected", self.serial_number)
            return []

        # Capture current event loop for thread-safe callback
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning("[%s] No running event loop", self.serial_number)
            return []

        for attempt in range(max_retries):
            # Register this attempt under its own sequence_id so a concurrent
            # request for a different nozzle size can't consume its response
            # (#1748) — the pending map is keyed by exactly the id we send.
            self._sequence_id += 1
            seq_id = str(self._sequence_id)
            request: dict = {"nozzle": nozzle_diameter, "event": asyncio.Event(), "profiles": None}
            self._pending_kprofile_requests[seq_id] = request

            # Send the command with nozzle_diameter filter
            command = {
                "print": {
                    "command": "extrusion_cali_get",
                    "filament_id": "",
                    "nozzle_diameter": nozzle_diameter,
                    "sequence_id": seq_id,
                }
            }

            logger.info(
                f"[{self.serial_number}] Requesting K-profiles for nozzle_diameter={nozzle_diameter} (attempt {attempt + 1}/{max_retries}, seq_id={seq_id})"
            )
            logger.debug("[%s] K-profile request JSON: %s", self.serial_number, json.dumps(command))

            # Wait for the response (the handler matches it back to this entry)
            try:
                self._client.publish(self.topic_publish, json.dumps(command), qos=1)
                await asyncio.wait_for(request["event"].wait(), timeout=timeout)
                profiles = request["profiles"] or []
                logger.info(
                    f"[{self.serial_number}] Got {len(profiles)} K-profiles for nozzle={nozzle_diameter} on attempt {attempt + 1}"
                )
                return profiles
            except TimeoutError:
                logger.warning(
                    f"[{self.serial_number}] Timeout on K-profiles request attempt {attempt + 1}/{max_retries}"
                )
                if attempt < max_retries - 1:
                    # Brief delay before retry
                    await asyncio.sleep(0.5)
            finally:
                self._pending_kprofile_requests.pop(seq_id, None)

        logger.error("[%s] Failed to get K-profiles after %s attempts", self.serial_number, max_retries)
        return []

    def _publish_cali_write(self, command: dict, seq_id: str) -> bool:
        """Publish a K-profile write and arm its ack slot.

        Registration happens before the publish because the printer answers in
        well under a second — measured at 70-150ms — which is comfortably
        before an async caller gets back to awaiting.
        """
        self._pending_cali_acks[seq_id] = None
        try:
            self._client.publish(self.topic_publish, json.dumps(command), qos=1)
        except Exception:
            self._pending_cali_acks.pop(seq_id, None)
            raise
        return True

    async def await_cali_ack(self, seq_id: str, timeout: float = 6.0) -> tuple[bool, str]:
        """Wait for the printer's verdict on a K-profile write.

        Returns ``(ok, detail)``. ``ok`` is False only when the printer
        explicitly said ``result: "fail"`` — a timeout returns True with a
        detail string, because "no answer" is not evidence of rejection and
        older firmware may not answer at all. Callers that need certainty read
        the calibration table back.

        Polled rather than event-driven on purpose: the ack is filled in by the
        MQTT callback thread, and polling a dict costs one lookup every 50ms
        for at most a few hundred milliseconds, against the cross-thread
        event plumbing it would otherwise take.
        """
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                ack = self._pending_cali_acks.get(seq_id)
                if ack is not None:
                    result = str(ack.get("result", "")).lower()
                    reason = str(ack.get("reason", "") or "")
                    if result == "fail":
                        return (False, reason or "printer reported failure")
                    return (True, reason)
                await asyncio.sleep(0.05)
        finally:
            self._pending_cali_acks.pop(seq_id, None)
        logger.warning("[%s] No ack for K-profile write seq=%s within %.1fs", self.serial_number, seq_id, timeout)
        return (True, "no acknowledgement from printer")

    def set_kprofile(
        self,
        filament_id: str,
        name: str,
        k_value: str,
        nozzle_diameter: str = "0.4",
        nozzle_id: str = "HS00-0.4",
        extruder_id: int = 0,
        setting_id: str | None = None,
        slot_id: int = 0,
        cali_idx: int | None = None,
    ) -> str | None:
        """Set/update a K-profile on the printer.

        Args:
            filament_id: Bambu filament identifier
            name: Profile name
            k_value: Pressure advance value (e.g., "0.020000")
            nozzle_diameter: Nozzle diameter (e.g., "0.4")
            nozzle_id: Nozzle identifier (e.g., "HS00-0.4")
            extruder_id: Extruder ID (0 or 1 for dual nozzle)
            setting_id: Existing setting ID for updates, None for new
            slot_id: Calibration index (cali_idx) for the profile
            cali_idx: For edits, the existing slot being edited (enables in-place edit)

        Returns:
            The sequence_id the command was sent under, so the caller can
            await the printer's verdict via await_cali_ack. None if the
            command could not be sent.
        """
        if not self._client or not self.state.connected:
            logger.warning("[%s] Cannot set K-profile: not connected", self.serial_number)
            return None

        self._sequence_id += 1
        seq_id = str(self._sequence_id)

        # Build the filament entry - printer uses cali_idx for profile identification
        # For new profiles (slot_id=0), use cali_idx=-1 to tell printer to create new slot
        # For edits, use the provided cali_idx or slot_id
        if cali_idx is not None:
            effective_cali_idx = cali_idx
        else:
            effective_cali_idx = -1 if slot_id == 0 else slot_id

        # Generate a setting_id for new profiles (required by printer)
        # Format: "PF" + 17 random digits
        import random

        if not setting_id and slot_id == 0:
            setting_id = f"PF{random.randint(10000000000000000, 99999999999999999)}"

        filament_entry = {
            "ams_id": 0,
            "cali_idx": effective_cali_idx,
            "extruder_id": extruder_id,
            "filament_id": filament_id,
            "k_value": k_value,
            "n_coef": "0.000000",
            "name": name,
            "nozzle_diameter": nozzle_diameter,
            "nozzle_id": nozzle_id,
            "setting_id": setting_id if setting_id else "",
            # 0, not -1. Single-nozzle firmware validates this field and
            # answers `result: "fail", reason: "invalid tray_id"` to -1 — while
            # applying the write anyway, so the rejection looked like noise.
            # Measured on an X1C: flipping only this value turns the ack into
            # `success` (#2718). BambuStudio always sends a real tray_id and
            # defaults it to 0 for a manually entered profile.
            "tray_id": 0,
        }

        command = {
            "print": {
                "command": "extrusion_cali_set",
                "filaments": [filament_entry],
                "nozzle_diameter": nozzle_diameter,
                "sequence_id": seq_id,
            }
        }

        command_json = json.dumps(command)
        logger.info(
            f"[{self.serial_number}] Setting K-profile: {name} = {k_value} (cali_idx={effective_cali_idx}, new={slot_id == 0})"
        )
        logger.debug("[%s] K-profile SET command: %s", self.serial_number, command_json)
        self._publish_cali_write(command, seq_id)
        return seq_id

    def set_kprofiles_batch(
        self,
        profiles: list[dict],
        nozzle_diameter: str = "0.4",
    ) -> str | None:
        """Set multiple K-profiles in a single command (for dual-nozzle).

        Args:
            profiles: List of profile dicts, each with:
                - filament_id, name, k_value, nozzle_id, extruder_id, setting_id (optional), slot_id
            nozzle_diameter: Common nozzle diameter for all profiles

        Returns:
            The sequence_id the command was sent under (see set_kprofile),
            or None if it could not be sent.
        """
        if not self._client or not self.state.connected:
            logger.warning("[%s] Cannot set K-profiles batch: not connected", self.serial_number)
            return None

        import random

        self._sequence_id += 1
        seq_id = str(self._sequence_id)

        filament_entries = []
        for p in profiles:
            slot_id = p.get("slot_id", 0)
            cali_idx = p.get("cali_idx")

            if cali_idx is not None:
                effective_cali_idx = cali_idx
            else:
                effective_cali_idx = -1 if slot_id == 0 else slot_id

            setting_id = p.get("setting_id")
            if not setting_id and slot_id == 0:
                setting_id = f"PF{random.randint(10000000000000000, 99999999999999999)}"

            filament_entries.append(
                {
                    "ams_id": 0,
                    "cali_idx": effective_cali_idx,
                    "extruder_id": p.get("extruder_id", 0),
                    "filament_id": p.get("filament_id", ""),
                    "k_value": p.get("k_value", "0.020000"),
                    "n_coef": "0.000000",
                    "name": p.get("name", ""),
                    "nozzle_diameter": nozzle_diameter,
                    "nozzle_id": p.get("nozzle_id", f"HS00-{nozzle_diameter}"),
                    "setting_id": setting_id if setting_id else "",
                    # See set_kprofile: -1 is rejected as "invalid tray_id" by
                    # single-nozzle firmware even though the write lands (#2718).
                    "tray_id": 0,
                }
            )

        command = {
            "print": {
                "command": "extrusion_cali_set",
                "filaments": filament_entries,
                "nozzle_diameter": nozzle_diameter,
                "sequence_id": seq_id,
            }
        }

        command_json = json.dumps(command)
        logger.info("[%s] Setting %s K-profiles in batch", self.serial_number, len(filament_entries))
        logger.debug("[%s] K-profile SET batch command: %s", self.serial_number, command_json)
        self._publish_cali_write(command, seq_id)
        return seq_id

    def delete_kprofile(
        self,
        cali_idx: int,
        filament_id: str,
        nozzle_id: str,
        nozzle_diameter: str = "0.4",
        extruder_id: int = 0,
        setting_id: str | None = None,
    ) -> str | None:
        """Delete a K-profile from the printer.

        Args:
            cali_idx: The calibration index (slot_id) of the profile to delete
            filament_id: Bambu filament identifier
            nozzle_id: Nozzle identifier (e.g., "HH00-0.4")
            nozzle_diameter: Nozzle diameter (e.g., "0.4")
            extruder_id: Extruder ID (0 or 1 for dual nozzle)
            setting_id: Unique setting identifier (for X1C series)

        Returns:
            The sequence_id the command was sent under (see set_kprofile),
            or None if it could not be sent.
        """
        if not self._client or not self.state.connected:
            logger.warning("[%s] Cannot delete K-profile: not connected", self.serial_number)
            return None

        self._sequence_id += 1
        seq_id = str(self._sequence_id)

        # Dual-nozzle K-profile delete uses the extruder_id/nozzle_id format;
        # single-nozzle printers (X1C/P1/A1/P2S/H2S) need the setting_id form.
        # Prefer runtime detection from device.extruder.info; fall back to
        # model name. H2S is single-nozzle but shares serial prefix "094" with
        # H2D, so a prefix-only check misclassified it (#1386).
        from backend.app.utils.printer_models import is_dual_nozzle_model

        is_dual_nozzle = self._is_dual_nozzle or is_dual_nozzle_model(self.model)

        if is_dual_nozzle:
            # H2D format: uses extruder_id, nozzle_id, nozzle_diameter
            command = {
                "print": {
                    "command": "extrusion_cali_del",
                    "sequence_id": seq_id,
                    "extruder_id": extruder_id,
                    "nozzle_id": nozzle_id,
                    "filament_id": filament_id,
                    "cali_idx": cali_idx,
                    "nozzle_diameter": nozzle_diameter,
                }
            }
        else:
            # X1C/P1/A1 format: include all fields like the set command
            # The delete command structure should match what set uses
            command = {
                "print": {
                    "command": "extrusion_cali_del",
                    "sequence_id": seq_id,
                    "filament_id": filament_id,
                    "cali_idx": cali_idx,
                    "setting_id": setting_id if setting_id else "",
                    "nozzle_diameter": nozzle_diameter,
                    "nozzle_id": nozzle_id,
                    "extruder_id": extruder_id,
                }
            }

        command_json = json.dumps(command)
        logger.info(
            f"[{self.serial_number}] Deleting K-profile: cali_idx={cali_idx}, filament={filament_id}, setting_id={setting_id}, dual={is_dual_nozzle}"
        )
        logger.debug("[%s] K-profile DELETE command: %s", self.serial_number, command_json)
        # QoS 1 for reliable delivery (at least once)
        self._publish_cali_write(command, seq_id)
        return seq_id
