"""Lagerbestands-Prognose-Alarme für den Druckplaner.

Aus ``print_scheduler.py`` ausgelagert: prüft stündlich im Hintergrund, ob
ein Filament-SKU den Nachbestellpunkt (``on_stock_reorder_alert``) oder die
Abbruchgrenze (``on_stock_break_alert``) erreicht, und merkt sich bereits
gemeldete Zustände in den Einstellungen.
"""

import importlib
import json
import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.settings import Settings
from backend.app.services import stock_forecast

logger = logging.getLogger("backend.app.services.print_scheduler")  # ein Logger für den ganzen Planer


def _rt():
    """Das Fassadenmodul, damit Patches an ``print_scheduler.<name>`` greifen."""
    return importlib.import_module("backend.app.services.print_scheduler")


class StockAlertsMixin:
    """Stündliche Bestandsprognose und Alarm-Versand; ``PrintScheduler`` erbt sie."""

    _notified_stock_alerts: dict[stock_forecast.SkuKey, tuple[str, frozenset[str]]]
    _stock_alerts_persisted: str | None
    _stock_forecast_next_check: float

    async def _check_stock_forecast(self, db: AsyncSession) -> None:
        """Alert when a filament SKU reaches its reorder point or is about to break (#2955).

        ``on_stock_reorder_alert`` and ``on_stock_break_alert`` have had a column,
        a schema field, a template and a UI toggle, and nothing that computes the
        condition -- the Forecast panel does it in the browser, so with no page
        open nothing could ever alert. This runs the same arithmetic
        (``stock_forecast``) from the scheduler loop.

        An alert is sent when a SKU *moves into* a condition, once, and again
        after the condition has cleared. A SKU that worsens from reorder to break
        alerts again as a break, because the panel treats the two as exclusive; one
        that eases from break back to reorder does not alert again.
        A SKU with alerts snoozed is treated as not alerting, so un-snoozing it
        while it is still low tells you.

        Time-gated to hourly for the reasons ``_check_filament_low`` is gated: the
        loop runs every 3 s while an upload is in flight, and the whole spool
        collection is read over HTTP in Spoolman mode. Both events default to off
        on every provider, so nothing is read unless a provider wants one.
        """
        rt = _rt()
        now = rt.time.monotonic()
        if now < self._stock_forecast_next_check:
            return
        self._stock_forecast_next_check = now + rt._STOCK_FORECAST_MIN_INTERVAL

        try:
            if self._stock_alerts_persisted is None:
                await self._load_stock_alerts(db)
            wanted = {
                "reorder": bool(await rt.notification_service._get_providers_for_event(db, "on_stock_reorder_alert")),
                "break": bool(await rt.notification_service._get_providers_for_event(db, "on_stock_break_alert")),
            }
            if not any(wanted.values()):
                # Nobody wants either event. Forget what was sent, so whoever
                # switches one on is told about the SKUs that are low now.
                self._notified_stock_alerts.clear()
                await self._save_stock_alerts(db)
                return

            forecasts = await self._stock_forecasts(db)
            if forecasts is None:
                # Spoolman unreachable. Deliberately not clearing the notified
                # set: a brief outage would otherwise re-alert every SKU when it
                # came back.
                return

            await self._emit_stock_alerts(db, forecasts, wanted)
            await self._save_stock_alerts(db)
        except Exception as e:
            logger.warning("Stock forecast check failed: %s", e, exc_info=True)

    def _serialize_stock_alerts(self) -> str:
        """The notified set as JSON, in a fixed order so an unchanged set compares equal."""
        rows = sorted([list(key), kind, sorted(events)] for key, (kind, events) in self._notified_stock_alerts.items())
        return json.dumps(rows)

    async def _load_stock_alerts(self, db: AsyncSession) -> None:
        """Read the notified set saved by the last run, once per process.

        A missing or unreadable row is an empty set: the worst that does is one
        repeat of what a restart used to cause every time.
        """
        setting_key = _rt()._STOCK_ALERTS_SETTING_KEY
        raw = (await db.execute(select(Settings).where(Settings.key == setting_key))).scalar_one_or_none()
        loaded: dict[stock_forecast.SkuKey, tuple[str, frozenset[str]]] = {}
        if raw and raw.value:
            try:
                for key, kind, events in json.loads(raw.value):
                    if len(key) == 4 and kind in ("reorder", "break"):
                        loaded[tuple(str(part) for part in key)] = (kind, frozenset(str(e) for e in events))
            except (ValueError, TypeError):
                logger.warning("Ignoring unreadable %s setting", setting_key)
                loaded = {}
        self._notified_stock_alerts = loaded
        self._stock_alerts_persisted = self._serialize_stock_alerts()

    async def _save_stock_alerts(self, db: AsyncSession) -> None:
        """Write the notified set to its settings row if it changed since it was last read or written."""
        serialized = self._serialize_stock_alerts()
        if serialized == self._stock_alerts_persisted:
            return
        from backend.app.core.db_dialect import upsert_setting

        await upsert_setting(db, Settings, _rt()._STOCK_ALERTS_SETTING_KEY, serialized)
        await db.commit()
        self._stock_alerts_persisted = serialized

    async def _stock_forecasts(self, db: AsyncSession) -> stock_forecast.ForecastMap | None:
        """Forecast every active SKU in whichever inventory mode is on. None if it cannot be read."""
        from backend.app.models.filament_sku_settings import FilamentSkuSettings

        rt = _rt()
        sf = rt.stock_forecast
        global_lead_time = max(0, await self._get_int_setting(db, "forecast_global_lead_time_days", default=0))
        sku_rows = (await db.execute(select(FilamentSkuSettings))).scalars().all()
        sku_settings = {
            sf.sku_key(row.material, row.subtype, row.brand, row.color_name): sf.SkuSettings(
                lead_time_days=row.lead_time_days,
                safety_margin_value=row.safety_margin_value,
                safety_margin_unit=row.safety_margin_unit,
                alerts_snoozed=bool(row.alerts_snoozed),
            )
            for row in sku_rows
        }

        if await self._get_bool_setting(db, "spoolman_enabled"):
            spools = await self._stock_spools_spoolman()
            if spools is None:
                return None
            # Spoolman owns the usage in this mode and PrintLab's own history
            # table holds nothing for those spools, so the rate is always the
            # delta rate. PrintLab's table is deliberately not consulted: its ids
            # are local spool ids, and a Spoolman id that happens to match one
            # (left over from before Spoolman was switched on) would borrow an
            # unrelated spool's history.
            history: dict[int, list[stock_forecast.UsageRecord]] = {}
        else:
            spools = await self._stock_spools_internal(db)
            history = await self._stock_usage_history(db)

        return sf.forecast_all(spools, history, sku_settings, global_lead_time, rt.utcnow_naive())

    async def _stock_spools_internal(self, db: AsyncSession) -> list[stock_forecast.StockSpool]:
        from backend.app.models.spool import Spool

        sf = _rt().stock_forecast
        rows = (await db.execute(select(Spool).where(Spool.archived_at.is_(None)))).scalars().all()
        return [
            sf.StockSpool(
                id=spool.id,
                material=spool.material,
                subtype=spool.subtype,
                brand=spool.brand,
                color_name=spool.color_name,
                label_weight=float(spool.label_weight or 0),
                weight_used=float(spool.weight_used or 0),
                weight_used_baseline=float(spool.weight_used_baseline or 0),
                created_at=spool.created_at,
            )
            for spool in rows
        ]

    async def _stock_usage_history(self, db: AsyncSession) -> dict[int, list[stock_forecast.UsageRecord]]:
        from backend.app.models.spool_usage_history import SpoolUsageHistory

        rt = _rt()
        sf = rt.stock_forecast
        rows = (
            await db.execute(
                select(SpoolUsageHistory.spool_id, SpoolUsageHistory.created_at, SpoolUsageHistory.weight_used)
                .order_by(SpoolUsageHistory.created_at.desc())
                .limit(rt._STOCK_FORECAST_HISTORY_LIMIT)
            )
        ).all()
        history: dict[int, list[stock_forecast.UsageRecord]] = {}
        for spool_id, created_at, weight_used in rows:
            if created_at is None:
                continue
            history.setdefault(spool_id, []).append(sf.UsageRecord(created_at, float(weight_used or 0)))
        return history

    async def _stock_spools_spoolman(self) -> list[stock_forecast.StockSpool] | None:
        """Spoolman's spools in the forecast's shape, or None when Spoolman cannot be reached.

        ``get_all_spools`` leaves archived spools out unless asked, which is the
        exclusion the internal query applies explicitly. ``_map_spoolman_spool``
        is the same mapping the Inventory page (and so the panel) reads.
        """
        from backend.app.api.routes._spoolman_helpers import _map_spoolman_spool
        from backend.app.services.spoolman import SpoolmanUnavailableError, get_spoolman_client

        sf = _rt().stock_forecast
        client = await get_spoolman_client()
        if client is None:
            logger.debug("Stock forecast skipped, no Spoolman client (spoolman_enabled without a URL?)")
            return None
        try:
            raw_spools = await client.get_all_spools()
        except SpoolmanUnavailableError as e:
            logger.debug("Stock forecast skipped, Spoolman unreachable: %s", e)
            return None

        spools: list[stock_forecast.StockSpool] = []
        for raw in raw_spools:
            try:
                mapped = _map_spoolman_spool(raw)
            except ValueError:
                continue
            created_at = None
            if mapped.get("created_at"):
                try:
                    created_at = datetime.fromisoformat(str(mapped["created_at"]).replace("Z", "+00:00"))
                except ValueError:
                    created_at = None
            spools.append(
                sf.StockSpool(
                    id=mapped["id"],
                    material=mapped["material"],
                    subtype=mapped.get("subtype"),
                    brand=mapped.get("brand"),
                    color_name=mapped.get("color_name"),
                    label_weight=float(mapped.get("label_weight") or 0),
                    weight_used=float(mapped.get("weight_used") or 0),
                    weight_used_baseline=float(mapped.get("weight_used_baseline") or 0),
                    created_at=created_at,
                    color_name_is_synthesized=bool(mapped.get("color_name_is_synthesized")),
                )
            )
        return spools

    async def _emit_stock_alerts(
        self,
        db: AsyncSession,
        forecasts: stock_forecast.ForecastMap,
        wanted: dict[str, bool],
    ) -> None:
        """Send the notifications for each SKU that has moved into a stock alert condition.

        A SKU in break has also reached its reorder point, so both events apply to
        it: the break event goes to providers that have it on, and the reorder event
        to the providers that have only that one on. A provider with both on gets the
        break and no second message.

        What is remembered per SKU is the condition and which events had a
        subscriber when it was sent. An event with no subscriber is forgotten, so
        switching it on later reports the SKUs already in that condition.
        """
        notif = _rt().notification_service
        active_events = {event for event, on in wanted.items() if on}
        for key, (forecast, spool) in forecasts.items():
            kind: str | None = None
            if not forecast.snoozed:
                if forecast.stock_break_alert:
                    kind = "break"
                elif forecast.reorder_alert:
                    kind = "reorder"
            applicable = {"break": {"break", "reorder"}, "reorder": {"reorder"}}.get(kind or "", set())
            events = applicable & active_events
            if not events:
                self._notified_stock_alerts.pop(key, None)
                continue

            previous = self._notified_stock_alerts.get(key)
            told = (previous[1] & active_events) if previous else frozenset()
            # Trimmed to the events this condition can send. That is what makes easing from
            # break back to reorder silent (the reorder event was told with the break) and
            # worsening again news again (the break event is no longer remembered).
            self._notified_stock_alerts[key] = (kind, frozenset((told | events) & applicable))
            # Recorded before sending, for the reason _emit_filament_low gives: a
            # provider that is down should lose this alert, not repeat it every hour.
            to_send = events - told

            # Both flags imply a positive rate and so a day count.
            days_left = forecast.days_remaining if forecast.days_remaining is not None else 0
            rate = forecast.daily_rate_g if forecast.daily_rate_g is not None else 0.0
            color = None if spool.color_name_is_synthesized else spool.color_name
            try:
                if "break" in to_send:
                    await notif.on_stock_break_alert(
                        spool.material,
                        spool.brand,
                        forecast.remaining_g,
                        rate,
                        days_left,
                        forecast.effective_lead_time_days,
                        db,
                        subtype=spool.subtype,
                        color=color,
                    )
                if "reorder" in to_send:
                    await notif.on_stock_reorder_alert(
                        spool.material,
                        spool.brand,
                        forecast.remaining_g,
                        rate,
                        days_left,
                        db,
                        subtype=spool.subtype,
                        color=color,
                        skip_break_subscribers=kind == "break",
                    )
            except Exception as e:
                logger.warning("Stock %s notification failed for %s: %s", kind, key, e)

        # A SKU with no spools left is no longer alerting.
        for key in [k for k in self._notified_stock_alerts if k not in forecasts]:
            del self._notified_stock_alerts[key]
