"""Hourly frost/economy policy for AirPatrol.

Requirements this module encodes:
- Hard floor ``floor_c`` (default 9°C): room must not go below this. At or
  under the floor we heat immediately — price, hysteresis, and min-off do
  not apply (frost protection always wins).
- Hysteresis band above the floor: ``reheat_c`` < ``maintain_c`` (defaults
  12°C / 14°C). Turn off at/above maintain; only *start* a new low-price
  boost once effective is below reheat. ``reheat_c`` must stay strictly
  above ``floor_c`` so economy cycling never replaces frost protection.
- Do not heat when price is high, unless at/under the hard floor.
- Prefer runs of at least ~2 decide cycles (default min on/off 120 min),
  except when the hard floor is breached.
- Idle means power OFF. The unit's setpoint floor is ~16°C, so we never
  "park" at 14°C on the device; we boost (default 20°C) or turn off.

Room temperature: trust the AirPatrol sensor while off; while heating, use a
slow house warm-up model (~1–2°C/h for ~30 m²) from the last trusted reading
so discharge-air spikes (e.g. 24°C after 30 min) do not stop the run early.
"""

from __future__ import annotations

from typing import Any

from .thermal import DEFAULT_HEAT_RISE_C_PER_HOUR, estimate_room_temp

# AirPatrol WiFi rejects / clamps setpoints below this.
UNIT_MIN_SETPOINT_C = 16.0
DEFAULT_HYSTERESIS_C = 2.0
DEFAULT_MIN_ON_MINUTES = 120
DEFAULT_MIN_OFF_MINUTES = 120


def decide_action(
    status: dict[str, Any],
    *,
    price_band: str | None = None,
    price_sek_per_kwh: float | None = None,
    floor_c: float = 9.0,
    maintain_c: float = 14.0,
    reheat_c: float | None = None,
    boost_setpoint_c: float = 20.0,
    min_on_minutes: int = DEFAULT_MIN_ON_MINUTES,
    min_off_minutes: int = DEFAULT_MIN_OFF_MINUTES,
    last_mode_change_minutes_ago: int | None = None,
    state: dict[str, Any] | None = None,
    heat_rise_c_per_hour: float = DEFAULT_HEAT_RISE_C_PER_HOUR,
    # Deprecated aliases kept so old callers keep working during transition.
    target_temp_c: float | None = None,
    heat_below_c: float | None = None,
) -> dict[str, Any]:
    """Return action leave|heat|off plus optional set fields.

    ``price_band`` must be relative to the last 24h spot window:
    ``low`` / ``mid`` / ``high`` / ``unknown``. Absolute SEK thresholds are not used.

    Boundaries (low → high): floor (hard) < reheat (hysteresis lower) <=
    maintain (hysteresis upper). Floor is absolute; hysteresis only applies
    above it. Turn off at/above ``maintain_c``; start a new low-price boost
    only below ``reheat_c`` (default maintain − 2°C).
    """
    if target_temp_c is not None:
        boost_setpoint_c = target_temp_c
    if heat_below_c is not None:
        maintain_c = heat_below_c

    if reheat_c is None:
        reheat_c = maintain_c - DEFAULT_HYSTERESIS_C

    if maintain_c <= floor_c:
        raise ValueError("maintain_c must be greater than floor_c")
    if not (floor_c < reheat_c <= maintain_c):
        raise ValueError(
            "reheat_c must stay strictly above floor_c and at/below maintain_c "
            f"(got floor={floor_c}, reheat={reheat_c}, maintain={maintain_c}). "
            "Hysteresis lower must not replace the hard 9°C frost floor."
        )
    if boost_setpoint_c < UNIT_MIN_SETPOINT_C:
        raise ValueError(
            f"boost_setpoint_c must be >= {UNIT_MIN_SETPOINT_C} "
            "(AirPatrol unit minimum)"
        )
    if heat_rise_c_per_hour < 0:
        raise ValueError("heat_rise_c_per_hour must be >= 0")

    band = (price_band or "unknown").lower().strip()
    if band not in {"low", "mid", "high", "unknown"}:
        raise ValueError("price_band must be low|mid|high|unknown")

    sensor = status.get("room_temp_c")
    mode = status.get("mode") or "off"
    on = mode != "off"
    thermal = estimate_room_temp(
        sensor_c=sensor if sensor is None else float(sensor),
        unit_on=on,
        state=state,
        heat_rise_c_per_hour=heat_rise_c_per_hour,
    )
    room = thermal.get("effective_c")

    reasons: list[str] = [
        f"effective={_fmt(room)} sensor={_fmt(sensor)} "
        f"thermal={thermal.get('source')} "
        f"floor={floor_c:.1f} reheat={reheat_c:.1f} maintain={maintain_c:.1f} "
        f"boost={boost_setpoint_c:.1f} mode={mode}"
    ]
    if thermal.get("hours_heating"):
        reasons.append(
            f"heating_for={thermal['hours_heating']}h "
            f"rise={heat_rise_c_per_hour:.2f}C/h "
            f"estimated={_fmt(thermal.get('estimated_c'))}"
        )
    reasons.extend(f"thermal:{n}" for n in thermal.get("notes") or [])

    if room is None:
        return _decision(
            "leave",
            reason="No room temperature available; refusing to change state",
            reasons=reasons + ["missing_room_temp"],
            thermal=thermal,
        )

    if price_sek_per_kwh is None:
        reasons.append(f"price_band={band} (relative to last 24h)")
    else:
        reasons.append(
            f"price={price_sek_per_kwh:.3f} SEK/kWh band={band} "
            "(relative to last 24h)"
        )
    price_band = band

    # 1) Hard floor: never allow room below floor_c. Frost wins over price,
    #    hysteresis, and min-off (we still respect min-on only when already
    #    heating with the right setpoint — no need to re-send).
    if room <= floor_c:
        if on and _setpoint_ok(status, boost_setpoint_c):
            return _decision(
                "leave",
                reason=(
                    f"Effective {room:.1f}C is at/under hard floor {floor_c:.1f}C; "
                    "already heating"
                ),
                reasons=reasons + ["at_or_below_floor", "already_heating"],
                thermal=thermal,
            )
        return _heat(
            boost_setpoint_c,
            reason=(
                f"Effective {room:.1f}C <= hard floor {floor_c:.1f}C; "
                f"heat now (frost protection; price band={price_band})"
            ),
            reasons=reasons + ["at_or_below_floor", "floor_overrides_min_off"],
            thermal=thermal,
        )

    # 2) At/above maintain: turn off (idle = power off).
    if room >= maintain_c:
        blocked = _short_cycle_block(
            on=on,
            want_on=False,
            last_mode_change_minutes_ago=last_mode_change_minutes_ago,
            min_on_minutes=min_on_minutes,
            min_off_minutes=min_off_minutes,
            reasons=reasons,
            thermal=thermal,
        )
        if blocked:
            return blocked
        if on:
            return _decision(
                "off",
                power="off",
                reason=(
                    f"Effective {room:.1f}C >= maintain {maintain_c:.1f}C; "
                    "turn off (idle)"
                ),
                reasons=reasons + ["at_maintain", "idle_off"],
                thermal=thermal,
            )
        return _decision(
            "leave",
            reason=(
                f"Effective {room:.1f}C >= maintain {maintain_c:.1f}C and unit is off"
            ),
            reasons=reasons + ["at_maintain", "already_off"],
            thermal=thermal,
        )

    # 3) Hysteresis band [reheat, maintain): do not start a new boost.
    #    If already heating and price is low, keep going until maintain.
    if room >= reheat_c:
        reasons.append(
            f"hysteresis_band reheat={reheat_c:.1f} maintain={maintain_c:.1f}"
        )
        if on:
            if price_band == "high":
                blocked = _short_cycle_block(
                    on=on,
                    want_on=False,
                    last_mode_change_minutes_ago=last_mode_change_minutes_ago,
                    min_on_minutes=min_on_minutes,
                    min_off_minutes=min_off_minutes,
                    reasons=reasons,
                    thermal=thermal,
                )
                if blocked:
                    return blocked
                return _decision(
                    "off",
                    power="off",
                    reason=(
                        f"Price is high and effective {room:.1f}C is above floor "
                        f"{floor_c:.1f}C; turn off"
                    ),
                    reasons=reasons + ["price_high_stop"],
                    thermal=thermal,
                )
            return _decision(
                "leave",
                reason=(
                    f"Effective {room:.1f}C still below maintain {maintain_c:.1f}C; "
                    "leaving current heat run until maintain"
                ),
                reasons=reasons + ["continue_existing_heat", "hysteresis"],
                thermal=thermal,
            )
        return _decision(
            "leave",
            reason=(
                f"Effective {room:.1f}C is between reheat {reheat_c:.1f}C and "
                f"maintain {maintain_c:.1f}C; hysteresis keeps unit off"
            ),
            reasons=reasons + ["hysteresis_hold_off"],
            thermal=thermal,
        )

    # 4) Between floor and reheat: price decides whether to start/keep heat.
    want_heat = price_band == "low"
    if price_band == "high":
        reasons.append("price_high_skip_maintain")
    elif price_band == "low":
        reasons.append("price_low_chase_maintain")
    else:
        reasons.append("price_not_low_skip_maintain")

    blocked = _short_cycle_block(
        on=on,
        want_on=want_heat,
        last_mode_change_minutes_ago=last_mode_change_minutes_ago,
        min_on_minutes=min_on_minutes,
        min_off_minutes=min_off_minutes,
        reasons=reasons,
        thermal=thermal,
    )
    if blocked:
        return blocked

    if want_heat:
        if on and _setpoint_ok(status, boost_setpoint_c):
            return _decision(
                "leave",
                reason=(
                    f"Effective {room:.1f}C < reheat {reheat_c:.1f}C; "
                    "price low and already heating"
                ),
                reasons=reasons + ["already_heating"],
                thermal=thermal,
            )
        return _heat(
            boost_setpoint_c,
            reason=(
                f"Effective {room:.1f}C < reheat {reheat_c:.1f}C and price is low; "
                f"boost to {boost_setpoint_c:.1f}C (maintain {maintain_c:.1f}C)"
            ),
            reasons=reasons,
            thermal=thermal,
        )

    if on:
        if price_band == "high":
            return _decision(
                "off",
                power="off",
                reason=(
                    f"Price is high and effective {room:.1f}C is above floor "
                    f"{floor_c:.1f}C; turn off"
                ),
                reasons=reasons + ["price_high_stop"],
                thermal=thermal,
            )
        return _decision(
            "leave",
            reason=(
                f"Effective {room:.1f}C still below maintain {maintain_c:.1f}C; "
                "leaving current heat run until maintain"
            ),
            reasons=reasons + ["continue_existing_heat"],
            thermal=thermal,
        )

    return _decision(
        "leave",
        reason=(
            f"Effective {room:.1f}C is between floor {floor_c:.1f}C and reheat "
            f"{reheat_c:.1f}C but price band is {price_band}; staying off"
        ),
        reasons=reasons + ["no_heat"],
        thermal=thermal,
    )


def _heat(
    boost_setpoint_c: float, *, reason: str, reasons: list[str], thermal: dict[str, Any]
) -> dict[str, Any]:
    return _decision(
        "heat",
        power="on",
        mode="heat",
        target_temp_c=boost_setpoint_c,
        reason=reason,
        reasons=reasons,
        thermal=thermal,
    )


def _decision(
    action: str,
    *,
    reason: str,
    reasons: list[str],
    thermal: dict[str, Any] | None = None,
    power: str | None = None,
    mode: str | None = None,
    target_temp_c: float | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "action": action,
        "reason": reason,
        "reasons": reasons,
    }
    if power is not None:
        out["power"] = power
    if mode is not None:
        out["mode"] = mode
    if target_temp_c is not None:
        out["target_temp_c"] = target_temp_c
    if thermal is not None:
        out["thermal"] = {
            "sensor_c": thermal.get("sensor_c"),
            "effective_c": thermal.get("effective_c"),
            "estimated_c": thermal.get("estimated_c"),
            "source": thermal.get("source"),
            "hours_heating": thermal.get("hours_heating"),
            "heat_rise_c_per_hour": thermal.get("heat_rise_c_per_hour"),
            "temp_at_heat_start_c": thermal.get("temp_at_heat_start_c"),
            "notes": thermal.get("notes"),
            "state": thermal.get("state"),
        }
    return out


def _setpoint_ok(status: dict[str, Any], boost_setpoint_c: float) -> bool:
    current = status.get("target_temp_c")
    return current is not None and abs(float(current) - boost_setpoint_c) < 0.2


def _short_cycle_block(
    *,
    on: bool,
    want_on: bool,
    last_mode_change_minutes_ago: int | None,
    min_on_minutes: int,
    min_off_minutes: int,
    reasons: list[str],
    thermal: dict[str, Any],
) -> dict[str, Any] | None:
    if last_mode_change_minutes_ago is None:
        return None
    tagged = reasons + [f"minutes_since_change={last_mode_change_minutes_ago}"]
    if on and not want_on and last_mode_change_minutes_ago < min_on_minutes:
        return _decision(
            "leave",
            reason=(
                f"Unit has only been on ~{last_mode_change_minutes_ago} min; "
                f"keeping heat (min on {min_on_minutes} min)"
            ),
            reasons=tagged + ["min_on_guard"],
            thermal=thermal,
        )
    if (not on) and want_on and last_mode_change_minutes_ago < min_off_minutes:
        return _decision(
            "leave",
            reason=(
                f"Unit turned off only ~{last_mode_change_minutes_ago} min ago; "
                f"waiting (min off {min_off_minutes} min)"
            ),
            reasons=tagged + ["min_off_guard"],
            thermal=thermal,
        )
    return None


def _fmt(value: float | None) -> str:
    return "None" if value is None else f"{value:.1f}C"
