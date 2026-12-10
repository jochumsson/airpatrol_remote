"""Outdoor conditions for decision history (Open-Meteo, no API key)."""

from __future__ import annotations

from typing import Any

from aiohttp import ClientSession

_USER_AGENT = "airpatrol_remote/0.1 (+personal heat controller)"

# Stockholm city centre — override with AIRPATROL_LAT / AIRPATROL_LON for the cottage.
DEFAULT_LAT = 59.3293
DEFAULT_LON = 18.0686

# WMO weather interpretation codes (Open-Meteo).
_WEATHER_LABELS: dict[int, str] = {
    0: "clear",
    1: "mainly_clear",
    2: "partly_cloudy",
    3: "overcast",
    45: "fog",
    48: "depositing_rime_fog",
    51: "drizzle_light",
    53: "drizzle",
    55: "drizzle_dense",
    56: "freezing_drizzle_light",
    57: "freezing_drizzle",
    61: "rain_light",
    63: "rain",
    65: "rain_heavy",
    66: "freezing_rain_light",
    67: "freezing_rain",
    71: "snow_light",
    73: "snow",
    75: "snow_heavy",
    77: "snow_grains",
    80: "rain_showers_light",
    81: "rain_showers",
    82: "rain_showers_violent",
    85: "snow_showers_light",
    86: "snow_showers",
    95: "thunderstorm",
    96: "thunderstorm_hail_light",
    99: "thunderstorm_hail",
}


def weather_label(code: int | None) -> str:
    if code is None:
        return ""
    return _WEATHER_LABELS.get(int(code), f"code_{int(code)}")


async def fetch_outdoor_weather(
    session: ClientSession,
    *,
    latitude: float = DEFAULT_LAT,
    longitude: float = DEFAULT_LON,
) -> dict[str, Any]:
    """Return current outdoor temp / weather / wind from Open-Meteo.

    On failure returns ``ok=False`` with empty fields so decide still records.
    """
    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "wind_speed_unit": "ms",
        "timezone": "Europe/Stockholm",
    }
    try:
        async with session.get(
            url,
            params=params,
            headers={"User-Agent": _USER_AGENT},
            timeout=20,
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()
    except Exception as exc:  # noqa: BLE001 — weather must not break decide
        return {
            "ok": False,
            "error": str(exc)[:200],
            "outdoor_c": None,
            "weather_code": None,
            "weather": "",
            "wind_ms": None,
            "latitude": latitude,
            "longitude": longitude,
            "source": "open-meteo",
        }

    current = data.get("current") or {}
    code = current.get("weather_code")
    try:
        code_i = int(code) if code is not None else None
    except (TypeError, ValueError):
        code_i = None
    outdoor = current.get("temperature_2m")
    wind = current.get("wind_speed_10m")
    return {
        "ok": True,
        "outdoor_c": float(outdoor) if outdoor is not None else None,
        "weather_code": code_i,
        "weather": weather_label(code_i),
        "wind_ms": float(wind) if wind is not None else None,
        "latitude": latitude,
        "longitude": longitude,
        "source": "open-meteo",
        "observed_at": current.get("time"),
    }
