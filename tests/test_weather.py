import asyncio
from unittest.mock import AsyncMock, MagicMock

from airpatrol_remote.weather import (
    DEFAULT_FACILITY_NAME,
    DEFAULT_LAT,
    DEFAULT_LON,
    facility_name,
    fetch_outdoor_weather,
    weather_label,
)


def test_weather_label_known_and_unknown():
    assert weather_label(0) == "clear"
    assert weather_label(3) == "overcast"
    assert weather_label(71) == "snow_light"
    assert weather_label(1234) == "code_1234"
    assert weather_label(None) == ""


def test_default_facility_is_raggaron():
    assert "Raggarön" in DEFAULT_FACILITY_NAME
    assert "Roslagen" in DEFAULT_FACILITY_NAME
    assert DEFAULT_LAT == 60.20
    assert DEFAULT_LON == 18.60
    assert facility_name() == DEFAULT_FACILITY_NAME


def test_fetch_outdoor_weather_ok():
    session = MagicMock()
    resp = AsyncMock()
    resp.__aenter__.return_value = resp
    resp.raise_for_status = MagicMock()
    resp.json = AsyncMock(
        return_value={
            "current": {
                "time": "2026-12-10T09:00",
                "temperature_2m": -2.4,
                "weather_code": 71,
                "wind_speed_10m": 3.5,
            }
        }
    )
    session.get.return_value = resp

    out = asyncio.run(
        fetch_outdoor_weather(
            session,
            latitude=DEFAULT_LAT,
            longitude=DEFAULT_LON,
            name=DEFAULT_FACILITY_NAME,
        )
    )
    assert out["ok"] is True
    assert out["outdoor_c"] == -2.4
    assert out["weather"] == "snow_light"
    assert out["weather_code"] == 71
    assert out["wind_ms"] == 3.5
    assert out["facility"] == DEFAULT_FACILITY_NAME
    assert out["source"] == "open-meteo"


def test_fetch_outdoor_weather_failure_is_soft():
    session = MagicMock()
    session.get.side_effect = RuntimeError("network down")
    out = asyncio.run(fetch_outdoor_weather(session))
    assert out["ok"] is False
    assert out["outdoor_c"] is None
    assert out["weather"] == ""
