from datetime import datetime
from zoneinfo import ZoneInfo

from airpatrol_remote.savings import summarize_savings_from_slots, _was_on_at

STOCKHOLM = ZoneInfo("Europe/Stockholm")


def test_savings_percent_independent_of_kw_and_half_day_off():
    slots = [
        {
            "SEK_per_kWh": 2.0,
            "time_start": "2026-12-08T00:00:00+01:00",
            "time_end": "2026-12-08T12:00:00+01:00",
        },
        {
            "SEK_per_kWh": 1.0,
            "time_start": "2026-12-08T12:00:00+01:00",
            "time_end": "2026-12-08T24:00:00+01:00",
        },
    ]
    # Fix invalid 24:00 — use next midnight
    slots[1]["time_end"] = "2026-12-09T00:00:00+01:00"

    # Off until noon, on afternoon
    events = [
        (datetime(2026, 12, 8, 0, 0, tzinfo=STOCKHOLM), False),
        (datetime(2026, 12, 8, 12, 0, tzinfo=STOCKHOLM), True),
    ]
    a = summarize_savings_from_slots(
        slots, events, pump_kw=1.0, price_surcharge_sek=0.0
    )
    b = summarize_savings_from_slots(
        slots, events, pump_kw=2.0, price_surcharge_sek=0.0
    )
    assert a["saved_pct"] == b["saved_pct"]
    assert a["hours_on"] == 12.0
    assert a["hours_off"] == 12.0
    # baseline = 2*12 + 1*12 = 36 price-hours; actual = 1*12 = 12; saved 24/36 = 66.7%
    assert a["saved_pct"] == 66.7
    assert a["baseline_sek"] == 36.0
    assert a["actual_sek"] == 12.0
    assert a["saved_sek"] == 24.0
    assert b["saved_sek"] == 48.0


def test_savings_include_moms_nat_surcharge():
    slots = [
        {
            "SEK_per_kWh": 2.0,
            "time_start": "2026-12-08T00:00:00+01:00",
            "time_end": "2026-12-08T12:00:00+01:00",
        },
        {
            "SEK_per_kWh": 1.0,
            "time_start": "2026-12-08T12:00:00+01:00",
            "time_end": "2026-12-09T00:00:00+01:00",
        },
    ]
    events = [
        (datetime(2026, 12, 8, 0, 0, tzinfo=STOCKHOLM), False),
        (datetime(2026, 12, 8, 12, 0, tzinfo=STOCKHOLM), True),
    ]
    # With +0.8: morning 2.8*12, afternoon 1.8*12; on only afternoon
    out = summarize_savings_from_slots(
        slots, events, pump_kw=1.0, price_surcharge_sek=0.8
    )
    assert out["baseline_sek"] == 55.2  # (2.8+1.8)*12
    assert out["actual_sek"] == 21.6  # 1.8*12
    assert out["saved_sek"] == 33.6


def test_was_on_defaults_false_before_events():
    events = [(datetime(2026, 12, 8, 10, 0, tzinfo=STOCKHOLM), True)]
    assert _was_on_at(events, datetime(2026, 12, 8, 9, 0, tzinfo=STOCKHOLM)) is False
    assert _was_on_at(events, datetime(2026, 12, 8, 11, 0, tzinfo=STOCKHOLM)) is True
