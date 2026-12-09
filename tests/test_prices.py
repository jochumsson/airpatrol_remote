from datetime import datetime
from zoneinfo import ZoneInfo

from airpatrol_remote.prices import _percentile, _slot_for, classify_price_band

STOCKHOLM = ZoneInfo("Europe/Stockholm")


def test_slot_for_picks_quarter_containing_now():
    slots = [
        {
            "SEK_per_kWh": 1.0,
            "time_start": "2026-12-09T13:00:00+01:00",
            "time_end": "2026-12-09T13:15:00+01:00",
        },
        {
            "SEK_per_kWh": 2.0,
            "time_start": "2026-12-09T13:15:00+01:00",
            "time_end": "2026-12-09T13:30:00+01:00",
        },
    ]
    when = datetime(2026, 12, 9, 13, 20, tzinfo=STOCKHOLM)
    assert _slot_for(when, slots)["SEK_per_kWh"] == 2.0


def test_relative_band_uses_last_24h_median_by_default():
    window = [1.0, 2.0, 3.0, 4.0]
    assert classify_price_band(1.5, window)["band"] == "low"  # <= median 2.5
    assert classify_price_band(3.5, window)["band"] == "high"


def test_percentile_dead_zone_creates_mid():
    window = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    mid = classify_price_band(
        5.5, window, low_percentile=40, high_percentile=60
    )
    assert mid["band"] == "mid"
    low = classify_price_band(
        2.0, window, low_percentile=40, high_percentile=60
    )
    assert low["band"] == "low"


def test_percentile_helper():
    assert _percentile([1, 2, 3, 4], 50) == 2.5
