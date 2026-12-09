from datetime import datetime
from zoneinfo import ZoneInfo

from airpatrol_remote.prices import _slot_for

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
