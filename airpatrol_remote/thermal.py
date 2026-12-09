"""Room-temperature trust model without an extra sensor.

AirPatrol's onboard reading spikes when the indoor unit blows heat onto it.
While the pump is off we trust the sensor. While it is on we estimate house
warm-up from the last trusted (off) reading using a slow ramp suitable for a
~30 m² space (~1–2°C per hour).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

DEFAULT_HEAT_RISE_C_PER_HOUR = 1.5
DEFAULT_OFF_SETTLE_MINUTES = 45


def estimate_room_temp(
    *,
    sensor_c: float | None,
    unit_on: bool,
    state: dict[str, Any] | None,
    now: datetime | None = None,
    heat_rise_c_per_hour: float = DEFAULT_HEAT_RISE_C_PER_HOUR,
    off_settle_minutes: int = DEFAULT_OFF_SETTLE_MINUTES,
) -> dict[str, Any]:
    """Return effective room temp + updated thermal fields for persistence."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    st = dict(state or {})
    last_trusted = _as_float(st.get("last_trusted_temp_c"))
    temp_at_start = _as_float(st.get("temp_at_heat_start_c"))
    heat_started_at = st.get("heat_started_at")

    if sensor_c is None:
        return {
            "sensor_c": None,
            "effective_c": None,
            "estimated_c": None,
            "source": "missing",
            "heat_rise_c_per_hour": heat_rise_c_per_hour,
            "hours_heating": None,
            "state": st,
            "notes": ["missing_sensor"],
        }

    notes: list[str] = []

    if not unit_on:
        st["heat_started_at"] = None
        st["temp_at_heat_start_c"] = None
        st["last_mode"] = "off"

        minutes_off = _minutes_since(st.get("last_change_at"), current)
        still_settling = (
            last_trusted is not None
            and minutes_off is not None
            and minutes_off < off_settle_minutes
            and sensor_c > last_trusted + 1.5
        )
        if still_settling:
            notes.append(
                f"off_settle sensor={sensor_c:.2f} keeping_trusted={last_trusted:.2f} "
                f"minutes_off={minutes_off}"
            )
            return {
                "sensor_c": sensor_c,
                "effective_c": last_trusted,
                "estimated_c": last_trusted,
                "source": "trusted_during_off_settle",
                "heat_rise_c_per_hour": heat_rise_c_per_hour,
                "hours_heating": 0.0,
                "state": st,
                "notes": notes,
            }

        # Idle and settled: trust the sensor.
        st["last_trusted_temp_c"] = sensor_c
        st["last_trusted_at"] = current.isoformat()
        return {
            "sensor_c": sensor_c,
            "effective_c": sensor_c,
            "estimated_c": sensor_c,
            "source": "sensor_trusted_off",
            "heat_rise_c_per_hour": heat_rise_c_per_hour,
            "hours_heating": 0.0,
            "state": st,
            "notes": notes + ["trusted_sensor_while_off"],
        }

    # Unit is heating: do not trust a runaway-high sensor.
    if heat_started_at is None or temp_at_start is None:
        # Anchor to last trusted off reading when possible.
        if last_trusted is not None and sensor_c > last_trusted + 1.0:
            temp_at_start = last_trusted
            notes.append("anchored_to_last_trusted_off")
        else:
            temp_at_start = sensor_c
            notes.append("anchored_to_current_sensor")
        heat_started_at = current.isoformat()
        st["heat_started_at"] = heat_started_at
        st["temp_at_heat_start_c"] = temp_at_start
        notes.append("heat_run_anchor_initialized")

    hours = _hours_since(heat_started_at, current) or 0.0
    estimated = float(temp_at_start) + heat_rise_c_per_hour * hours
    # Prefer the colder of sensor vs model so a spiked sensor cannot force "warm enough".
    effective = min(sensor_c, estimated)
    source = "estimated_while_heating"
    if sensor_c <= estimated + 0.3:
        notes.append("sensor_not_above_model")
    else:
        notes.append(
            f"sensor_rejected_as_spike sensor={sensor_c:.2f} estimated={estimated:.2f}"
        )

    st["heat_started_at"] = heat_started_at
    st["temp_at_heat_start_c"] = temp_at_start
    st["last_mode"] = "heat"
    # Keep last_trusted as the pre-heat ambient; do not overwrite with spiked values.

    return {
        "sensor_c": sensor_c,
        "effective_c": effective,
        "estimated_c": estimated,
        "temp_at_heat_start_c": temp_at_start,
        "source": source,
        "heat_rise_c_per_hour": heat_rise_c_per_hour,
        "hours_heating": round(hours, 3),
        "state": st,
        "notes": notes,
    }


def apply_decision_to_state(
    state: dict[str, Any],
    *,
    unit_id: str,
    decision: dict[str, Any],
    thermal: dict[str, Any],
    applied: bool,
    sensor_c: float | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Merge thermal state and record mode transitions after a decide cycle."""
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)

    out = dict(thermal.get("state") or state or {})
    out["unit_id"] = unit_id
    action = decision.get("action")
    previous_mode = (state or {}).get("last_mode") or out.get("last_mode")

    if action == "heat" and applied:
        out["last_mode"] = "heat"
        out["last_change_at"] = current.isoformat()
        start_temp = out.get("temp_at_heat_start_c")
        if start_temp is None:
            trusted = _as_float(out.get("last_trusted_temp_c"))
            out["temp_at_heat_start_c"] = (
                trusted if trusted is not None else sensor_c
            )
        if not out.get("heat_started_at"):
            out["heat_started_at"] = current.isoformat()
    elif action == "off" and applied:
        out["last_mode"] = "off"
        out["last_change_at"] = current.isoformat()
        out["heat_started_at"] = None
        out["temp_at_heat_start_c"] = None
        # Keep pre-heat trusted ambient; post-heat sensor is often still spiked.
    elif action == "leave":
        if out.get("last_mode") is None and previous_mode:
            out["last_mode"] = previous_mode

    # Keep trusted ambient from the thermal pass. Do NOT copy heat_started_at /
    # temp_at_heat_start_c / last_mode from thermal here — that snapshot was
    # taken before apply, so it would wipe a just-applied heat/off transition.
    thermal_state = thermal.get("state") or {}
    for key in ("last_trusted_temp_c", "last_trusted_at"):
        if key in thermal_state:
            out[key] = thermal_state[key]

    if action == "off" and applied:
        out["last_mode"] = "off"
        out["heat_started_at"] = None
        out["temp_at_heat_start_c"] = None

    out["last_effective_temp_c"] = thermal.get("effective_c")
    out["last_sensor_temp_c"] = sensor_c
    out["last_thermal_source"] = thermal.get("source")
    return out


def _hours_since(iso_ts: str | None, now: datetime) -> float | None:
    minutes = _minutes_since(iso_ts, now)
    if minutes is None:
        return None
    return minutes / 60.0


def _minutes_since(iso_ts: str | None, now: datetime) -> int | None:
    if not iso_ts:
        return None
    try:
        then = datetime.fromisoformat(iso_ts)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return max(0, int((now - then).total_seconds() // 60))


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
