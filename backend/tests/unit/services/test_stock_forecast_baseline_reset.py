"""T7d-08: ``delta_rate`` after a baseline reset ("Verbrauch zurücksetzen").

Before the fix the numerator (consumption since the baseline) was divided by
the spool's full purchase age, so a spool bought 90 days ago and reset shortly
before computed ~1.2 g/day instead of a plausible ~55 g/day — and the reorder
alerts stayed silent for weeks. The denominator is now the shorter of the two
spans (purchase age vs. the earliest moment consistent with the baseline
crossing in the consumption history); where the anchor is unknown, the alarms
carry the reason instead of a silently skewed number.
"""

from datetime import datetime, timedelta, timezone

from backend.app.services.stock_forecast import (
    StockSpool,
    UsageRecord,
    delta_rate,
    forecast_sku,
)

NOW = datetime(2026, 9, 30, 12, 0, tzinfo=timezone.utc)


def _ago(days: float) -> datetime:
    return (NOW - timedelta(days=days)).replace(tzinfo=None)  # naive UTC, like the DB


def _spool(spool_id: int, used: float, age_days: float, baseline: float = 0) -> StockSpool:
    return StockSpool(
        id=spool_id,
        material="PLA",
        subtype="Basic",
        brand="Bambu Lab",
        color_name="Black",
        label_weight=1000,
        weight_used=used,
        weight_used_baseline=baseline,
        created_at=_ago(age_days),
    )


def test_rate_after_reset_uses_the_shorter_span():
    """90-day-old spool, baseline reset shortly before, history since the reset.

    Consumption since reset = 300 − 190 = 110 g. The first post-reset record
    (starting cumulative 190 ≥ baseline 190) sits 2 days ago, so the span is
    the shorter of the purchase age (90 d) and the reset span (2 d) → 55 g/day
    instead of 1.22 g/day.
    """
    spool = _spool(1, 300, 90, baseline=190)
    history = {
        1: [
            UsageRecord(created_at=_ago(40), weight_used=100.0),
            UsageRecord(created_at=_ago(20), weight_used=90.0),
            UsageRecord(created_at=_ago(2), weight_used=60.0),
        ]
    }
    rate = delta_rate([spool], NOW, history)
    assert rate is not None
    assert rate == (300 - 190) / 2  # 55 g/day


def test_rate_without_history_falls_back_to_the_purchase_span():
    """No local history (Spoolman style): the old purchase-span fallback."""
    spool = _spool(1, 300, 90, baseline=190)
    rate = delta_rate([spool], NOW, None)
    assert rate == (300 - 190) / 90


def test_pre_reset_records_do_not_shrink_the_span():
    """Records that completed only the baseline consumption are pre-reset."""
    spool = _spool(1, 300, 90, baseline=250)
    history = {
        1: [
            UsageRecord(created_at=_ago(80), weight_used=150.0),
            UsageRecord(created_at=_ago(60), weight_used=100.0),  # cumulative reaches the baseline here
            UsageRecord(created_at=_ago(3), weight_used=200.0),
            UsageRecord(created_at=_ago(1), weight_used=60.0),
        ]
    }
    # The 3-day record *starts* at cumulative 250 ≥ baseline → anchor 3 days
    # ago. 50 g since the reset over the shorter span → 50/3 instead of 50/90.
    rate = delta_rate([spool], NOW, history)
    assert rate == 50.0 / 3.0


def test_forecast_notes_the_baseline_fallback_reason():
    """Alarme nennen den Grund: Baseline-Reset, geschätzte Rate."""
    from backend.app.services.stock_forecast import SkuSettings

    spool = _spool(1, 300, 90, baseline=190)
    forecast = forecast_sku([spool], {}, SkuSettings(), 7, NOW)
    assert forecast.daily_rate_g is not None
    assert forecast.rate_note is not None
    assert "Baseline-Reset" in forecast.rate_note

    # A SKU without any baseline keeps no note: the rate is not estimate-based.
    clean = _spool(2, 300, 10, baseline=0)
    clean_forecast = forecast_sku([clean], {}, SkuSettings(), 7, NOW)
    assert clean_forecast.rate_note is None
