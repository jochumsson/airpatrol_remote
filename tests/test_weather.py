import asyncio
from unittest.mock import AsyncMock, MagicMock

from airpatrol_remote.weather import fetch_outdoor_weather, weather_label


def test_weather_label_known_and_unknown():
    assert weather_label(0) == "clear"
    assert weather_label(3) == "overcast"
    assert weather_label(71) == "snow_light"
    assert weather_label(1234) == "code_1234"
    assert weather_label(None) == ""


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

    out = asyncio.run(fetch_outdoor_weather(session, latitude=59.3, longitude=18.0))
    assert out["ok"] is True
    assert out["outdoor_c"] == -2.4
    assert out["weather"] == "snow_light"
    assert out["weather_code"] == 71
    assert out["wind_ms"] == 3.5
    assert out["source"] == "open-meteo"


def test_fetch_outdoor_weather_failure_is_soft():
    session = MagicMock()
    session.get.side_effect = RuntimeError("network down")
    out = asyncio.run(fetch_outdoor_weather(session))
    assert out["ok"] is False
    assert out["outdoor_c"] is None
    assert out["weather"] == ""
