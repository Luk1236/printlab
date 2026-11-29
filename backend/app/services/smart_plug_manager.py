"""Manager for smart plug automation and delayed turn-off."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.tasks import spawn_background_task
from backend.app.services.energy_plug import is_script_plug
from backend.app.services.homeassistant import homeassistant_service
from backend.app.services.printer_manager import printer_manager
from backend.app.services.rest_smart_plug import rest_smart_plug_service
from backend.app.services.tasmota import tasmota_service
from backend.app.utils.local_time import next_local_hour, to_naive_utc, utcnow_naive

if TYPE_CHECKING:
    from backend.app.models.smart_plug import SmartPlug

logger = logging.getLogger(__name__)

# T8h-04: hourly lifetime-counter snapshots only back Today/Yesterday derivation
# (a two-day window) and the archives' per-print deltas (bounded by print
# length). Anything older than this is history nobody queries — on the Pi's SD
# card the table would otherwise grow ~8.8k rows per plug per year, forever.
SNAPSHOT_RETENTION_DAYS = 180

# T8h-05: how far back from the current tick the scheduler still fires a
# scheduled minute. A tick body that runs longer than the 60 s sleep (dead
# network on a plug, 10 s HTTP timeouts) used to skip the exact "%H:%M"
# equality and the switch never happened. The window is capped so a long stall
# does not fire a hours-old switch out of nowhere.
SCHEDULE_CATCHUP_MINUTES = 5

_MINUTES_PER_DAY = 24 * 60


class SmartPlugManager:
    """Manages smart plug automation and delayed turn-off."""

    def __init__(self):
        self._pending_off: dict[int, asyncio.Task] = {}  # plug_id -> task
        self._loop: asyncio.AbstractEventLoop | None = None
        self._scheduler_task: asyncio.Task | None = None
        self._snapshot_task: asyncio.Task | None = None
        # plug_id -> executed key ("on:YYYY-MM-DD:<minute>"); the date scope
        # makes the dedup expire at midnight, which the old plain "HH:MM" key
        # never did (a schedule used to fire once ever, not once per day).
        self._last_schedule_check: dict[int, str] = {}
        # T8h-05: day-minute (0..1439) of the previous schedule tick. Missing
        # minutes between the previous and the current tick are compensated.
        self._last_schedule_tick_minute: int | None = None

    async def get_service_for_plug(self, plug: "SmartPlug", db: AsyncSession | None = None):
        """Get the appropriate service for the plug type.

        For HA plugs, configures the service with current settings from DB.
        """
        if plug.plug_type == "homeassistant":
            # Configure HA service with current settings
            await self._configure_ha_service(db)
            return homeassistant_service
        if plug.plug_type == "rest":
            return rest_smart_plug_service
        return tasmota_service

    async def _configure_ha_service(self, db: AsyncSession | None = None):
        """Configure the HA service with URL and token from settings."""
        from backend.app.api.routes.settings import get_homeassistant_settings

        try:
            if db:
                # Use provided session
                ha_settings = await get_homeassistant_settings(db)
            else:
                # Create new session
                from backend.app.core.database import async_session

                async with async_session() as session:
                    ha_settings = await get_homeassistant_settings(session)

            homeassistant_service.configure(ha_settings["ha_url"], ha_settings["ha_token"])
        except Exception as e:
            logger.warning("Failed to configure HA service: %s", e)

    def set_event_loop(self, loop: asyncio.AbstractEventLoop):
        """Set the event loop for async operations."""
        self._loop = loop

    def start_scheduler(self):
        """Start the background scheduler for time-based plug control."""
        if self._scheduler_task is None:
            self._scheduler_task = asyncio.create_task(self._schedule_loop())
            logger.info("Smart plug scheduler started")
        if self._snapshot_task is None:
            self._snapshot_task = asyncio.create_task(self._snapshot_loop())
            logger.info("Smart plug energy snapshot loop started")

    def stop_scheduler(self):
        """Stop the background scheduler."""
        if self._scheduler_task:
            self._scheduler_task.cancel()
            self._scheduler_task = None
            logger.info("Smart plug scheduler stopped")
        if self._snapshot_task:
            self._snapshot_task.cancel()
            self._snapshot_task = None
            logger.info("Smart plug energy snapshot loop stopped")

    async def _schedule_loop(self):
        """Background loop that checks scheduled on/off times every minute."""
        while True:
            try:
                await self._check_schedules()
            except Exception as e:
                logger.error("Error in schedule check: %s", e)

            # Wait until the next minute
            await asyncio.sleep(60)

    async def _snapshot_loop(self):
        """Background loop that captures each plug's lifetime energy counter.

        Powers date-range queries in "total consumption" energy mode (#941) and,
        since #2539, the derived Today / Yesterday figures for every plug that
        reports only a cumulative counter.

        Ticks on the local hour rather than every 3600s from boot. That is what
        makes the derivation exact: a drifting timer leaves the last snapshot
        before midnight up to an hour early, and an hour of a printer's draw is
        a real number of watt-hours to lose off the day boundary. Aligning to the
        *local* hour also lands a tick on local midnight in the half-hour-offset
        timezones (India, Nepal), where midnight is not on a UTC hour at all.
        """
        # Short warm-up delay so other services finish booting; still gives us an
        # initial snapshot well before the first boundary.
        await asyncio.sleep(30)
        while True:
            try:
                await self._capture_energy_snapshots()
            except Exception as e:
                logger.error("Error in energy snapshot capture: %s", e)

            now = datetime.now(timezone.utc)
            delay = (next_local_hour(now) - now).total_seconds()
            await asyncio.sleep(max(delay, 60))

    async def _capture_energy_snapshots(self):
        """Capture one energy snapshot row per plug with a usable lifetime counter."""
        from backend.app.core.database import async_session
        from backend.app.models.smart_plug import SmartPlug
        from backend.app.models.smart_plug_energy_snapshot import SmartPlugEnergySnapshot

        async with async_session() as db:
            plugs_result = await db.execute(select(SmartPlug).where(SmartPlug.enabled.is_(True)))
            plugs = list(plugs_result.scalars().all())
            if not plugs:
                return

            # Naive UTC: the column is naive, and asyncpg rejects an aware value
            # outright (SQLite quietly drops the offset, which is why this went
            # unnoticed — on Postgres the whole capture raised).
            now = utcnow_naive()
            captured = 0
            for plug in plugs:
                # MQTT plugs only publish a "today" counter that resets at midnight —
                # they can never feed cumulative snapshots, so skip them outright to
                # avoid a noisy tasmota-service fallback attempt on an IP-less plug.
                if plug.plug_type == "mqtt":
                    continue
                try:
                    service = await self.get_service_for_plug(plug, db)
                    energy = await service.get_energy(plug)
                except Exception as e:
                    logger.debug("Snapshot: failed to read energy from plug %s: %s", plug.id, e)
                    continue
                if not energy:
                    continue
                lifetime = energy.get("total")
                if lifetime is None:
                    # The plug exposes no cumulative counter — a REST plug with only
                    # rest_energy_path set, say. Nothing to snapshot, and its Today
                    # comes straight from the device anyway.
                    continue
                db.add(
                    SmartPlugEnergySnapshot(
                        plug_id=plug.id,
                        recorded_at=now,
                        lifetime_kwh=float(lifetime),
                    )
                )
                captured += 1

            if captured:
                await db.commit()
                logger.info("Captured %d energy snapshot(s)", captured)

            # T8h-04: retention run in the same hourly rhythm as capture.
            # Hourly snapshots older than SNAPSHOT_RETENTION_DAYS are deleted —
            # the Today/Yesterday derivation only ever looks two local
            # midnights back, and archives compute per-print deltas from
            # bounded windows, so nobody queries further back than this.
            await self._prune_old_snapshots(db)

    async def _prune_old_snapshots(self, db: AsyncSession) -> int:
        """Delete lifetime-counter snapshots older than SNAPSHOT_RETENTION_DAYS."""
        from backend.app.models.smart_plug_energy_snapshot import SmartPlugEnergySnapshot

        cutoff = utcnow_naive() - timedelta(days=SNAPSHOT_RETENTION_DAYS)
        result = await db.execute(delete(SmartPlugEnergySnapshot).where(SmartPlugEnergySnapshot.recorded_at < cutoff))
        pruned = result.rowcount or 0
        if pruned:
            await db.commit()
            logger.info(
                "Pruned %d energy snapshot(s) older than %d days (cutoff %s UTC)",
                pruned,
                SNAPSHOT_RETENTION_DAYS,
                cutoff.isoformat(),
            )
        return pruned

    @staticmethod
    def _minutes_in_tick_window(prev_minute: int | None, current_minute: int) -> list[int]:
        """T8h-05: schedule minutes that the current tick is responsible for.

        Returns day-minutes (0..1439) strictly after ``prev_minute`` up to and
        including ``current_minute`` (wrapping over midnight), capped at
        SCHEDULE_CATCHUP_MINUTES — this is what makes a tick that ran long
        (a dead plug's 10 s-timeout chain inside the previous check) still fire
        the minute it skipped, instead of the exact string equality silently
        dropping the switch.

        With no previous tick (first run after start) only the current minute
        is considered: compensating arbitrary pre-boot minutes would fire a
        schedule left over from yesterday's wall clock.
        """
        if prev_minute is None:
            return [current_minute]
        span = (current_minute - prev_minute) % _MINUTES_PER_DAY
        if span == 0:
            # Same wall-clock minute as the last tick (DST edge, restart).
            return [current_minute]
        if span > SCHEDULE_CATCHUP_MINUTES:
            # The loop stalled for a long time — deliberately fire nothing and
            # let the next minute resume normally (no surprise hours-late off).
            logger.warning(
                "Schedule loop skipped %d minute(s); ignoring catch-up beyond %d minute(s)",
                span,
                SCHEDULE_CATCHUP_MINUTES,
            )
            return []
        return [(prev_minute + offset) % _MINUTES_PER_DAY for offset in range(1, span + 1)]

    @staticmethod
    def _parse_schedule_minute(value: str | None) -> int | None:
        """Convert an "HH:MM" schedule time to a day-minute (0..1439), or None."""
        if not value:
            return None
        try:
            hour, minute = value.split(":")
            hour_i, minute_i = int(hour), int(minute)
        except (ValueError, AttributeError):
            return None
        if 0 <= hour_i < 24 and 0 <= minute_i < 60:
            return hour_i * 60 + minute_i
        return None

    async def _check_schedules(self):
        """Check all plugs for scheduled on/off times.

        T8h-05: compares day-minutes (0–1440) inside the tick window from the
        previous check, so a switch minute is executed exactly once even when
        the previous check ran long enough to skip over it. The dedup key is
        scoped to the concrete date, so the same minute fires again every day
        (the old "%H:%M" key blocked every later day after the first run).
        """
        from backend.app.core.database import async_session
        from backend.app.models.smart_plug import SmartPlug

        now = datetime.now()
        current_minute = now.hour * 60 + now.minute
        day_tag = now.strftime("%Y-%m-%d")
        minutes = self._minutes_in_tick_window(self._last_schedule_tick_minute, current_minute)
        self._last_schedule_tick_minute = current_minute

        if not minutes:
            # The loop stalled for longer than the catch-up window (T8h-05) —
            # deliberately fire nothing; the next minute resumes normally.
            return

        async with async_session() as db:
            result = await db.execute(
                select(SmartPlug).where(
                    SmartPlug.enabled.is_(True),
                    SmartPlug.schedule_enabled.is_(True),
                )
            )
            plugs = result.scalars().all()

            for plug in plugs:
                on_minute = self._parse_schedule_minute(plug.schedule_on_time)
                off_minute = self._parse_schedule_minute(plug.schedule_off_time)
                if on_minute is None and off_minute is None:
                    continue

                service = await self.get_service_for_plug(plug, db)

                for minute in minutes:
                    # Check if we should turn on
                    if minute == on_minute:
                        executed_key = f"on:{day_tag}:{minute}"
                        if self._last_schedule_check.get(plug.id) != executed_key:
                            logger.info(
                                "Schedule: Turning on plug '%s' at %02d:%02d", plug.name, minute // 60, minute % 60
                            )
                            success = await service.turn_on(plug)
                            if success:
                                plug.last_state = "ON"
                                plug.last_checked = utcnow_naive()
                                self._last_schedule_check[plug.id] = executed_key

                    # Check if we should turn off
                    if minute == off_minute:
                        executed_key = f"off:{day_tag}:{minute}"
                        if self._last_schedule_check.get(plug.id) != executed_key:
                            logger.info(
                                "Schedule: Turning off plug '%s' at %02d:%02d", plug.name, minute // 60, minute % 60
                            )
                            success = await service.turn_off(plug)
                            if success:
                                plug.last_state = "OFF"
                                plug.last_checked = utcnow_naive()
                                self._last_schedule_check[plug.id] = executed_key
                                # Mark printer offline if this plug feeds it (#2629)
                                if plug.printer_id and plug.controls_printer_power:
                                    printer_manager.mark_printer_offline(plug.printer_id)

            await db.commit()

    async def _get_plugs_for_printer(self, printer_id: int, db: AsyncSession) -> list["SmartPlug"]:
        """Get all smart plugs linked to a printer for automation control."""
        from backend.app.models.smart_plug import SmartPlug

        result = await db.execute(select(SmartPlug).where(SmartPlug.printer_id == printer_id))
        return list(result.scalars().all())

    async def get_plugs_for_printer(self, printer_id: int, db: AsyncSession) -> list["SmartPlug"]:
        """Öffentlicher Zugang zum Plug-Suchen-Helfer (T8g-15): fremde Dienste
        (z. B. die Obico-Aktionen) nutzen dies statt des Unterstrich-Privaten."""
        return await self._get_plugs_for_printer(printer_id, db)

    async def on_print_start(self, printer_id: int, db: AsyncSession):
        """Called when a print starts - turn on all plugs linked to this printer."""
        plugs = await self._get_plugs_for_printer(printer_id, db)

        if not plugs:
            return

        for plug in plugs:
            if not plug.enabled:
                logger.debug("Smart plug '%s' is disabled, skipping auto-on", plug.name)
                continue

            # Cancel any pending off task FIRST — a re-print must abort a
            # scheduled auto-off regardless of the plug's auto_on setting
            # (#1890). Previously this lived behind the auto_on gate, so a plug
            # with auto_on disabled kept its pending off and cut power mid-print.
            self._cancel_pending_off(plug.id)

            if not plug.auto_on:
                logger.debug("Smart plug '%s' auto_on is disabled", plug.name)
                continue

            # Turn on the plug
            logger.info("Print started on printer %s, turning on plug '%s'", printer_id, plug.name)
            try:
                service = await self.get_service_for_plug(plug, db)
                success = await service.turn_on(plug)

                if success:
                    plug.last_state = "ON"
                    plug.last_checked = utcnow_naive()
                    plug.auto_off_executed = False  # Reset flag when turning on
            except Exception as e:
                logger.warning("Failed to turn on plug '%s' for printer %s: %s", plug.name, printer_id, e)

        await db.commit()

    async def on_print_complete(self, printer_id: int, status: str, db: AsyncSession):
        """Called when a print completes - schedule turn off for all plugs linked to this printer.

        Only triggers auto-off on successful completion (status='completed').
        Failed prints keep the printer powered on for user investigation.
        """
        # Only auto-off on successful completion, not on failures
        if status != "completed":
            logger.info(
                "Print on printer %s ended with status '%s', skipping auto-off to allow investigation",
                printer_id,
                status,
            )
            return

        plugs = await self._get_plugs_for_printer(printer_id, db)

        if not plugs:
            return

        for plug in plugs:
            if not plug.enabled:
                logger.debug("Smart plug '%s' is disabled, skipping auto-off", plug.name)
                continue

            if not plug.auto_off:
                logger.debug("Smart plug '%s' auto_off is disabled", plug.name)
                continue

            # Skip auto-off for HA script entities (scripts can only be triggered, not turned off)
            if is_script_plug(plug):
                logger.debug("Smart plug '%s' is a HA script entity, skipping auto-off", plug.name)
                continue

            logger.info(
                "Print completed successfully on printer %s, scheduling turn-off for plug '%s'",
                printer_id,
                plug.name,
            )

            self._schedule_off_per_mode(plug, printer_id)

    def _schedule_off_per_mode(self, plug: "SmartPlug", printer_id: int):
        """Schedule an auto-off using the plug's configured off strategy.

        Honours the per-plug ``off_delay_mode`` — ``time`` waits
        ``off_delay_minutes``; ``temperature`` waits until the nozzle drops
        below ``off_temp_threshold`` (#1890 — the queue/scheduler auto-off
        paths used to hardcode 50°C / 600s and ignore these settings). Both
        branches register a cancellable task in ``_pending_off``, so a re-print
        cancels the pending off via :meth:`on_print_start`.
        """
        if plug.off_delay_mode == "temperature":
            self._schedule_temp_based_off(plug, printer_id, plug.off_temp_threshold)
        else:
            # Default / "time": also the safe fallback for any unexpected value.
            self._schedule_delayed_off(plug, printer_id, plug.off_delay_minutes * 60)

    async def schedule_off_after_queue_job(self, printer_id: int, db: AsyncSession):
        """Schedule auto-off for a printer after a queue job that opted in.

        The print-queue "auto off after this job" toggle (`auto_off_after`) is
        a per-job override, independent of the plug's global ``auto_off`` flag —
        so unlike :meth:`on_print_complete` this does NOT gate on ``plug.auto_off``.
        It still honours ``enabled`` and skips HA-script entities (which can only
        be triggered, not turned off), and uses each plug's configured off
        strategy via :meth:`_schedule_off_per_mode`. Replaces the three inline
        ``wait_for_cooldown(50°C, 600s)`` blocks that ignored plug settings,
        fired on the cooldown *timeout* regardless of print state, and could not
        be cancelled by a re-print (#1890).
        """
        plugs = await self._get_plugs_for_printer(printer_id, db)
        for plug in plugs:
            if not plug.enabled:
                logger.debug("Smart plug '%s' is disabled, skipping queue auto-off", plug.name)
                continue
            if is_script_plug(plug):
                logger.debug("Smart plug '%s' is a HA script entity, skipping queue auto-off", plug.name)
                continue
            logger.info(
                "Queue job finished on printer %s, scheduling turn-off for plug '%s'",
                printer_id,
                plug.name,
            )
            self._schedule_off_per_mode(plug, printer_id)

    async def on_drying_complete(self, printer_id: int, db: AsyncSession):
        """Schedule turn-off for plugs flagged ``auto_off_after_drying`` when
        an AMS drying cycle finishes on this printer (#1349).

        Mirrors :meth:`on_print_complete` but uses the drying-specific
        toggle and delay. Iterates every plug linked to the printer and
        fires only on the ones the user has opted-in via the per-plug
        toggle. Always uses the time-delay branch — temperature-based
        cooldown is about the printer's hotend, which isn't meaningful
        after a drying cycle (AMS chamber is the thing that's hot, and
        PrintLab doesn't track its temperature).
        """
        plugs = await self._get_plugs_for_printer(printer_id, db)
        if not plugs:
            return

        for plug in plugs:
            if not plug.enabled:
                logger.debug("Smart plug '%s' is disabled, skipping drying auto-off", plug.name)
                continue

            if not plug.auto_off_after_drying:
                logger.debug("Smart plug '%s' auto_off_after_drying is disabled, skipping", plug.name)
                continue

            # HA script entities can only be triggered, not turned off — same
            # guard the print-finish path uses.
            if is_script_plug(plug):
                logger.debug("Smart plug '%s' is a HA script entity, skipping drying auto-off", plug.name)
                continue

            logger.info(
                "Drying completed on printer %s, scheduling turn-off for plug '%s' in %d min",
                printer_id,
                plug.name,
                plug.off_delay_after_drying_minutes,
            )
            self._schedule_delayed_off(plug, printer_id, plug.off_delay_after_drying_minutes * 60)

    def _schedule_delayed_off(self, plug: "SmartPlug", printer_id: int, delay_seconds: int):
        """Schedule turn-off after delay.

        T8h-15: the task deliberately receives only the plug's *id* (plus the
        printer id and the delay). The plug's row used to be copied into the
        task closure — ip, HA entity, username, password and every REST field
        frozen at schedule time — so a user editing the plug during the delay
        fired the old credentials, and a deleted plug fired a phantom. The
        executor loads the plug fresh from the DB when the delay is up.
        """
        # Cancel any existing task for this plug
        self._cancel_pending_off(plug.id)

        logger.info("Scheduling turn-off for plug '%s' in %s seconds", plug.name, delay_seconds)

        # Mark as pending in database (survives restarts)
        spawn_background_task(self._mark_auto_off_pending(plug.id, True), name=f"plug-auto-off-pending-{plug.id}")

        task = asyncio.create_task(self._fire_off_after_delay(plug.id, printer_id, delay_seconds))
        self._pending_off[plug.id] = task

    async def _load_plug(self, plug_id: int) -> "SmartPlug | None":
        """Freshly load the plug row for an auto-off execution (T8h-15).

        A detached but fully loaded instance: the executor only reads
        attributes, never writes. A plug deleted while an off was pending
        returns None, which cancels the off instead of firing stale fields.
        """
        from backend.app.core.database import async_session
        from backend.app.models.smart_plug import SmartPlug

        async with async_session() as db:
            result = await db.execute(select(SmartPlug).where(SmartPlug.id == plug_id))
            return result.scalar_one_or_none()

    async def _fire_off_after_delay(self, plug_id: int, printer_id: int, delay_seconds: int):
        """Wait and turn off (T8h-15 executor for the time-based auto-off)."""
        try:
            await asyncio.sleep(delay_seconds)

            # #1890: never cut power while a print is loaded / running. The
            # delay fires unconditionally after N minutes, so if the user
            # re-started (or reprinted) in the meantime, the printer is active
            # again — skip the off and clear the pending flag rather than
            # killing the print mid-way.
            if printer_id and printer_manager.is_print_active(printer_id):
                logger.info(
                    "Skipping auto-off for plug %s: printer %s is printing again (state=%s)",
                    plug_id,
                    printer_id,
                    getattr(printer_manager.get_status(printer_id), "state", "unknown"),
                )
                await self._mark_auto_off_pending(plug_id, False)
                return

            plug = await self._load_plug(plug_id)
            if plug is None:
                logger.warning("Skipping auto-off for plug %s: plug was deleted while the off was pending", plug_id)
                return

            # HA scripts can only be triggered, never "turned off" — same guard
            # the scheduling paths apply before the delay started.
            if is_script_plug(plug):
                logger.debug("Skipping auto-off for plug %s: it is a HA script entity", plug_id)
                return
            if not plug.enabled:
                logger.debug("Skipping auto-off for plug %s: plug is disabled", plug_id)
                return

            # Fresh fields come straight from the loaded row (T8h-15).
            service = await self.get_service_for_plug(plug)
            success = await service.turn_off(plug)
            if success:
                logger.info("Turned off plug %s after time delay", plug_id)
                # Mark auto_off_executed in database and update printer status
                await self._mark_auto_off_executed(plug_id)
                # Mark the printer as offline immediately — but only when this
                # plug actually feeds the printer (#2629).
                if plug.printer_id and plug.controls_printer_power:
                    printer_manager.mark_printer_offline(plug.printer_id)
            else:
                # T8h-07: a failed off used to leave auto_off_pending set
                # forever, and the next restart then executed the hours-old
                # intention as a surprise off. Record the failure and clear the
                # pending state instead.
                logger.warning(
                    "Auto-off for plug %s failed (device unreachable); clearing pending state — "
                    "no surprise off on the next restart",
                    plug_id,
                )
                await self._mark_auto_off_pending(plug_id, False)

        except asyncio.CancelledError:
            logger.debug("Delayed turn-off cancelled for plug %s", plug_id)
        finally:
            self._pending_off.pop(plug_id, None)

    def _schedule_temp_based_off(self, plug: "SmartPlug", printer_id: int, temp_threshold: int):
        """Monitor temperature and turn off below threshold.

        T8h-15: like the time-mode executor, only the plug *id* rides in the
        task; the executor loads the plug row fresh when the cooldown is done.
        """
        # Cancel any existing task for this plug
        self._cancel_pending_off(plug.id)

        logger.info("Scheduling temperature-based turn-off for plug '%s' (threshold: %s°C)", plug.name, temp_threshold)

        # Mark as pending in database (survives restarts)
        spawn_background_task(self._mark_auto_off_pending(plug.id, True), name=f"plug-auto-off-pending-{plug.id}")

        task = asyncio.create_task(self._temp_off_after_cooldown(plug.id, printer_id, temp_threshold))
        self._pending_off[plug.id] = task

    async def _temp_off_after_cooldown(self, plug_id: int, printer_id: int | None, temp_threshold: int):
        """Poll temperature until below threshold, then turn off.

        For dual-extruder printers (H2 series), checks both nozzles.
        T8h-12: the every-10-seconds status line moved to DEBUG and only fires
        on a temperature change — up to 360 INFO lines per plug per print
        previously flushed the SD-card log for no diagnostic value.
        T8h-15: the plug's credentials are re-read from the DB at fire time.
        T8h-07: an exhausted cooldown clears the pending flag so a restart
        cannot later surprise-off.
        """
        try:
            check_interval = 10  # seconds
            max_wait = 3600  # 1 hour max
            elapsed = 0
            last_tick_log: str | None = None

            while elapsed < max_wait:
                status = printer_manager.get_status(printer_id) if printer_id else None

                if status:
                    temps = status.temperatures or {}
                    nozzle_temp = temps.get("nozzle", 999)
                    # Check second nozzle for dual-extruder printers (H2 series)
                    nozzle_2_temp = temps.get("nozzle_2")

                    # Get the maximum temperature across all nozzles
                    max_nozzle_temp = nozzle_temp
                    if nozzle_2_temp is not None:
                        max_nozzle_temp = max(nozzle_temp, nozzle_2_temp)

                    # T8h-12: debug-only, and only when something actually moved.
                    tick_log = f"n1={nozzle_temp},n2={nozzle_2_temp},max={max_nozzle_temp}"
                    if tick_log != last_tick_log:
                        logger.debug(
                            "Temp check plug %s: nozzle=%s°C nozzle2=%s°C (threshold: %s°C)",
                            plug_id,
                            nozzle_temp,
                            nozzle_2_temp,
                            temp_threshold,
                        )
                        last_tick_log = tick_log

                    if max_nozzle_temp < temp_threshold:
                        # #1890: the nozzle can dip below the threshold between
                        # a finished print and a fresh one starting (e.g. a
                        # touchscreen reprint during the PREPARE/heating phase).
                        # Guard the turn-off so we never cut power on a loaded
                        # print; keep polling until it's genuinely idle again.
                        if printer_id and printer_manager.is_print_active(printer_id):
                            logger.info(
                                "Deferring temp-based auto-off for plug %s: printer %s is printing again (state=%s)",
                                plug_id,
                                printer_id,
                                getattr(printer_manager.get_status(printer_id), "state", "unknown"),
                            )
                            await asyncio.sleep(check_interval)
                            elapsed += check_interval
                            continue

                        plug = await self._load_plug(plug_id)
                        if plug is None:
                            logger.warning(
                                "Skipping temp-based auto-off for plug %s: plug was deleted while the off was pending",
                                plug_id,
                            )
                            return
                        if is_script_plug(plug):
                            logger.debug("Skipping temp-based auto-off for plug %s: it is a HA script entity", plug_id)
                            return
                        if not plug.enabled:
                            logger.debug("Skipping temp-based auto-off for plug %s: plug is disabled", plug_id)
                            return

                        # Fresh fields come straight from the loaded row (T8h-15).
                        service = await self.get_service_for_plug(plug)
                        success = await service.turn_off(plug)
                        logger.info(
                            f"Turned off plug {plug_id} after nozzle temp dropped to "
                            f"{max_nozzle_temp}°C (threshold: {temp_threshold}°C)"
                        )

                        # Mark auto_off_executed in database and update printer status
                        if success:
                            await self._mark_auto_off_executed(plug_id)
                            # Mark the printer as offline immediately — but only
                            # when this plug actually feeds the printer (#2629).
                            if plug.printer_id and plug.controls_printer_power:
                                printer_manager.mark_printer_offline(plug.printer_id)
                        else:
                            # T8h-07: same as the time-mode executor — do not
                            # leave the pending flag behind for a restart off.
                            logger.warning(
                                "Temp-based auto-off request for plug %s failed; clearing pending state", plug_id
                            )
                            await self._mark_auto_off_pending(plug_id, False)

                        return

                await asyncio.sleep(check_interval)
                elapsed += check_interval

            if elapsed >= max_wait:
                # T8h-07: a timed-out cooldown previously left auto_off_pending
                # set, so the *next restart* executed the stale off — a
                # surprise hours later. Log it and clear the flag.
                logger.warning("Temperature-based turn-off timed out for plug %s after %ss", plug_id, max_wait)
                await self._mark_auto_off_pending(plug_id, False)

        except asyncio.CancelledError:
            logger.debug("Temperature-based turn-off cancelled for plug %s", plug_id)
        finally:
            self._pending_off.pop(plug_id, None)

    async def _mark_auto_off_pending(self, plug_id: int, pending: bool):
        """Mark a plug as having a pending auto-off (survives restarts)."""
        try:
            from backend.app.core.database import async_session
            from backend.app.models.smart_plug import SmartPlug

            async with async_session() as db:
                result = await db.execute(select(SmartPlug).where(SmartPlug.id == plug_id))
                plug = result.scalar_one_or_none()
                if plug:
                    plug.auto_off_pending = pending
                    plug.auto_off_pending_since = utcnow_naive() if pending else None
                    await db.commit()
                    logger.debug("Marked plug %s auto_off_pending=%s", plug_id, pending)
        except Exception as e:
            logger.warning("Failed to update plug %s pending state: %s", plug_id, e)

    async def _mark_auto_off_executed(self, plug_id: int):
        """Disable auto-off after it was executed (one-shot behavior unless persistent)."""
        try:
            from backend.app.core.database import async_session
            from backend.app.models.smart_plug import SmartPlug

            async with async_session() as db:
                result = await db.execute(select(SmartPlug).where(SmartPlug.id == plug_id))
                plug = result.scalar_one_or_none()
                if plug:
                    if not plug.auto_off_persistent:
                        plug.auto_off = False  # Disable auto-off (one-shot behavior)
                    plug.auto_off_executed = False  # Reset the flag
                    plug.auto_off_pending = False  # Clear pending state
                    plug.auto_off_pending_since = None
                    plug.last_state = "OFF"
                    plug.last_checked = utcnow_naive()
                    await db.commit()
                    if plug.auto_off_persistent:
                        logger.info("Auto-off executed for plug %s (persistent, stays enabled)", plug_id)
                    else:
                        logger.info("Auto-off executed and disabled for plug %s", plug_id)
        except Exception as e:
            logger.warning("Failed to update plug %s after auto-off: %s", plug_id, e)

    def _cancel_pending_off(self, plug_id: int):
        """Cancel any pending off task for this plug."""
        if plug_id in self._pending_off:
            logger.debug("Cancelling pending turn-off for plug %s", plug_id)
            self._pending_off[plug_id].cancel()
            del self._pending_off[plug_id]
            # Clear pending state in database
            spawn_background_task(self._mark_auto_off_pending(plug_id, False), name=f"plug-auto-off-pending-{plug_id}")

    def cancel_all_pending(self):
        """Cancel all pending turn-off tasks."""
        for plug_id in list(self._pending_off.keys()):
            self._cancel_pending_off(plug_id)

    async def resume_pending_auto_offs(self):
        """Resume any pending auto-offs that were interrupted by a restart.

        Called on startup to check for plugs that had auto-off pending but
        never completed (e.g., due to service restart). T8h-07: the pending
        state can only survive to this point un-executed, never as an
        hours-old surprise — the executors clear it as soon as an off fails.
        """
        try:
            from backend.app.core.database import async_session
            from backend.app.models.smart_plug import SmartPlug

            async with async_session() as db:
                # Find all plugs with pending auto-off
                result = await db.execute(
                    select(SmartPlug).where(
                        SmartPlug.auto_off_pending.is_(True),
                        SmartPlug.printer_id.isnot(None),
                    )
                )
                pending_plugs = result.scalars().all()

                for plug in pending_plugs:
                    # Check how long it's been pending (timeout after 2 hours)
                    if plug.auto_off_pending_since:
                        pending_since = to_naive_utc(plug.auto_off_pending_since)
                        elapsed = (utcnow_naive() - pending_since).total_seconds()
                        if elapsed > 7200:  # 2 hours
                            logger.warning(
                                f"Auto-off for plug '{plug.name}' was pending for {elapsed / 60:.0f} minutes, "
                                f"clearing stale pending state"
                            )
                            plug.auto_off_pending = False
                            plug.auto_off_pending_since = None
                            await db.commit()
                            continue

                    logger.info("Resuming pending auto-off for plug '%s' (printer %s)", plug.name, plug.printer_id)

                    # #1890: never resume a power-off onto a live print. If the
                    # printer started a new print during the downtime, the stale
                    # pending off must be dropped, not executed — same guard the
                    # live off-executors use.
                    if printer_manager.is_print_active(plug.printer_id):
                        logger.info(
                            "Not resuming auto-off for plug '%s': printer %s is printing (state=%s); clearing pending",
                            plug.name,
                            plug.printer_id,
                            getattr(printer_manager.get_status(plug.printer_id), "state", "unknown"),
                        )
                        plug.auto_off_pending = False
                        plug.auto_off_pending_since = None
                        await db.commit()
                        continue

                    # Resume the appropriate off mode
                    if plug.off_delay_mode == "temperature":
                        self._schedule_temp_based_off(plug, plug.printer_id, plug.off_temp_threshold)
                    else:
                        # For time mode, just turn off immediately since delay already passed
                        logger.info("Time-based auto-off was pending, turning off plug '%s' now", plug.name)

                        service = await self.get_service_for_plug(plug, db)
                        success = await service.turn_off(plug)
                        if success:
                            await self._mark_auto_off_executed(plug.id)
                            if plug.controls_printer_power:
                                printer_manager.mark_printer_offline(plug.printer_id)
                        else:
                            # T8h-07: same treatment as the live executors —
                            # log the failure and clear the pending state.
                            logger.warning("Resumed auto-off for plug '%s' failed; clearing pending state", plug.name)
                            plug.auto_off_pending = False
                            plug.auto_off_pending_since = None
                            await db.commit()

                if pending_plugs:
                    logger.info("Resumed %s pending auto-off(s)", len(pending_plugs))

        except Exception as e:
            logger.warning("Failed to resume pending auto-offs: %s", e)


# Global singleton
smart_plug_manager = SmartPlugManager()
