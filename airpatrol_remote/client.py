"""Thin helpers around the AirPatrol cloud API."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, TypeVar

from aiohttp import ClientSession
from airpatrol.api import AirPatrolAPI, AirPatrolError

from .decide import UNIT_MIN_SETPOINT_C

T = TypeVar("T")

# api.apsrvd.io /command is intermittently 502 (empty body) even when auth works.
# Keep attempts few and spaced out — do not hammer the cloud gateway.
_DEFAULT_ATTEMPTS = 3  # 1 try + up to 2 retries
_DEFAULT_BASE_DELAY_S = 5.0
_DEFAULT_MAX_DELAY_S = 20.0

__all__ = [
    "UNIT_MIN_SETPOINT_C",
    "connect",
    "get_status",
    "set_climate",
    "summarize_unit",
]


async def connect(session: ClientSession, email: str, password: str) -> AirPatrolAPI:
    """Authenticate with the AirPatrol cloud (same path as the app)."""
    return await AirPatrolAPI.authenticate(session, email, password)


def _is_transient(exc: BaseException) -> bool:
    msg = str(exc)
    return any(code in msg for code in ("502", "503", "504"))


def _backoff_seconds(attempt: int, base_delay_s: float, max_delay_s: float) -> float:
    """Exponential backoff after failed attempt 0, 1, … (5s then 10s, capped)."""
    return min(max_delay_s, base_delay_s * (2**attempt))


async def _with_retries(
    op: Callable[[], Awaitable[T]],
    *,
    attempts: int = _DEFAULT_ATTEMPTS,
    base_delay_s: float = _DEFAULT_BASE_DELAY_S,
    max_delay_s: float = _DEFAULT_MAX_DELAY_S,
) -> T:
    """Retry transient AirPatrol gateway errors with slow exponential backoff."""
    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    last: BaseException | None = None
    for attempt in range(attempts):
        try:
            return await op()
        except AirPatrolError as exc:
            last = exc
            if not _is_transient(exc) or attempt == attempts - 1:
                raise
            await asyncio.sleep(_backoff_seconds(attempt, base_delay_s, max_delay_s))
    assert last is not None
    raise last


def summarize_unit(unit: dict[str, Any]) -> dict[str, Any]:
    """Normalize one unit into a compact status dict for agents/scripts."""
    climate = unit.get("climate") or {}
    params = climate.get("ParametersData") or {}
    pump_power = params.get("PumpPower")
    pump_mode = params.get("PumpMode")

    if pump_power == "on" and pump_mode:
        mode = pump_mode
    else:
        mode = "off"

    return {
        "unit_id": unit.get("unit_id"),
        "name": unit.get("name"),
        "model": unit.get("model"),
        "hwid": unit.get("hwid"),
        "room_temp_c": _as_float(climate.get("RoomTemp")),
        "room_humidity_pct": _as_float(climate.get("RoomHumidity")),
        "target_temp_c": _as_float(params.get("PumpTemp")),
        "mode": mode,
        "pump_power": pump_power,
        "pump_mode": pump_mode,
        "fan_speed": params.get("FanSpeed"),
        "swing": params.get("Swing"),
        "raw_parameters": params,
    }


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


async def get_status(
    api: AirPatrolAPI, unit_id: str | None = None
) -> list[dict[str, Any]]:
    """Fetch status for all units, or one unit if unit_id is set."""
    units = await _with_retries(api.get_data)
    summaries = [summarize_unit(unit) for unit in units]
    if unit_id:
        summaries = [s for s in summaries if s["unit_id"] == unit_id]
        if not summaries:
            raise ValueError(f"No unit found with id {unit_id!r}")
    return summaries


async def set_climate(
    api: AirPatrolAPI,
    unit_id: str,
    *,
    power: str | None = None,
    mode: str | None = None,
    target_temp_c: float | None = None,
    fan_speed: str | None = None,
    swing: str | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Update climate parameters. Pass only fields you want to change.

    power: on | off
    mode: heat | cool (ignored when power=off)
    fan_speed: min | max | auto
    swing: on | off
    """
    climate = await _with_retries(lambda: api.get_unit_climate_data(unit_id))
    params = dict(climate.get("ParametersData") or {})
    changes: dict[str, Any] = {}

    if power is not None:
        if power not in {"on", "off"}:
            raise ValueError("power must be 'on' or 'off'")
        params["PumpPower"] = power
        changes["PumpPower"] = power

    if mode is not None:
        if mode not in {"heat", "cool"}:
            raise ValueError("mode must be 'heat' or 'cool'")
        params["PumpMode"] = mode
        changes["PumpMode"] = mode
        if power is None and params.get("PumpPower") != "on":
            params["PumpPower"] = "on"
            changes["PumpPower"] = "on"

    if target_temp_c is not None:
        if not UNIT_MIN_SETPOINT_C <= target_temp_c <= 30:
            raise ValueError(
                f"target_temp_c must be between {UNIT_MIN_SETPOINT_C} and 30 "
                "(AirPatrol unit minimum setpoint)"
            )
        params["PumpTemp"] = f"{target_temp_c:.3f}"
        changes["PumpTemp"] = params["PumpTemp"]

    if fan_speed is not None:
        if fan_speed not in {"min", "max", "auto"}:
            raise ValueError("fan_speed must be 'min', 'max', or 'auto'")
        params["FanSpeed"] = fan_speed
        changes["FanSpeed"] = fan_speed

    if swing is not None:
        if swing not in {"on", "off"}:
            raise ValueError("swing must be 'on' or 'off'")
        params["Swing"] = swing
        changes["Swing"] = swing

    if not changes:
        raise ValueError("No changes requested")

    payload = dict(climate)
    payload["ParametersData"] = params

    if dry_run:
        return {
            "dry_run": True,
            "unit_id": unit_id,
            "changes": changes,
            "would_send": payload,
        }

    result = await _with_retries(lambda: api.set_unit_climate_data(unit_id, payload))
    return {
        "dry_run": False,
        "unit_id": unit_id,
        "changes": changes,
        "result": result,
    }
