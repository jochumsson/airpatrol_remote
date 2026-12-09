"""Hourly frost/economy policy for AirPatrol.

Requirements this module encodes:
- Keep the house above ``floor_c`` (default 10°C) — heat even if price is high.
- Try to maintain ``maintain_c`` (default 12°C) — heat when price is low.
- Do not heat when price is high, unless below the hard floor.
- Idle means power OFF. The unit's setpoint floor is ~16°C, so we never
  "park" at 12°C on the device; we boost (default 20°C) or turn off.
"""

from __future__ import annotations

from typing import Any

# AirPatrol WiFi rejects / clamps setpoints below this.
UNIT_MIN_SETPOINT_C = 16.0


def decide_action(
    status: dict[str, Any],
    *,
    price_sek_per_kwh: float | None = None,
    floor_c: float = 10.0,
    maintain_c: float = 12.0,
    boost_setpoint_c: float = 20.0,
    price_low_below_sek: float = 1.0,
    price_high_above_sek: float = 1.5,
    min_on_minutes: int = 45,
    min_off_minutes: int = 30,
    last_mode_change_minutes_ago: int | None = None,
    # Deprecated aliases kept so old CLI flags keep working during transition.
    target_temp_c: float | None = None,
    heat_below_c: float | None = None,
    expensive_above_sek: float | None = None,
) -> dict[str, Any]:
    """Return action leave|heat|off plus optional set fields."""
    if target_temp_c is not None:
        boost_setpoint_c = target_temp_c
    if heat_below_c is not None:
        # Old flag meant "heat below this comfort temp"; map to maintain.
        maintain_c = heat_below_c
    if expensive_above_sek is not None:
        price_high_above_sek = expensive_above_sek

    if maintain_c <= floor_c:
        raise ValueError("maintain_c must be greater than floor_c")
    if boost_setpoint_c < UNIT_MIN_SETPOINT_C:
        raise ValueError(
            f"boost_setpoint_c must be >= {UNIT_MIN_SETPOINT_C} "
            "(AirPatrol unit minimum)"
        )
    if price_low_below_sek > price_high_above_sek:
        raise ValueError("price_low_below_sek must be <= price_high_above_sek")

    room = status.get("room_temp_c")
    mode = status.get("mode") or "off"
    on = mode != "off"
    reasons: list[str] = [
        f"room={_fmt(room)} floor={floor_c:.1f} maintain={maintain_c:.1f} "
        f"boost={boost_setpoint_c:.1f} mode={mode}"
    ]

    if room is None:
        return _decision(
            "leave",
            reason="No room temperature available; refusing to change state",
            reasons=reasons + ["missing_room_temp"],
        )

    price_band = _price_band(
        price_sek_per_kwh,
        low_below=price_low_below_sek,
        high_above=price_high_above_sek,
    )
    if price_sek_per_kwh is None:
        reasons.append("price=unknown")
    else:
        reasons.append(
            f"price={price_sek_per_kwh:.3f} SEK/kWh band={price_band} "
            f"(low<={price_low_below_sek:.2f} high>={price_high_above_sek:.2f})"
        )

    # 1) Hard floor: always heat, even when price is high.
    if room < floor_c:
        blocked = _short_cycle_block(
            on=on,
            want_on=True,
            last_mode_change_minutes_ago=last_mode_change_minutes_ago,
            min_on_minutes=min_on_minutes,
            min_off_minutes=min_off_minutes,
            reasons=reasons,
        )
        if blocked:
            return blocked
        if on and _setpoint_ok(status, boost_setpoint_c):
            return _decision(
                "leave",
                reason=(
                    f"Room {room:.1f}C is below hard floor {floor_c:.1f}C; "
                    "already heating"
                ),
                reasons=reasons + ["below_floor", "already_heating"],
            )
        return _heat(
            room,
            boost_setpoint_c,
            reason=(
                f"Room {room:.1f}C < hard floor {floor_c:.1f}C; "
                f"heat now (price band={price_band})"
            ),
            reasons=reasons + ["below_floor", "price_override"],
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
        )
        if blocked:
            return blocked
        if on:
            return _decision(
                "off",
                power="off",
                reason=(
                    f"Room {room:.1f}C >= maintain {maintain_c:.1f}C; "
                    "turn off (idle)"
                ),
                reasons=reasons + ["at_maintain", "idle_off"],
            )
        return _decision(
            "leave",
            reason=(
                f"Room {room:.1f}C >= maintain {maintain_c:.1f}C and unit is off"
            ),
            reasons=reasons + ["at_maintain", "already_off"],
        )

    # 3) Between floor and maintain: price decides.
    #    high → do not heat; low → heat; mid/unknown → do not start heating.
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
    )
    if blocked:
        return blocked

    if want_heat:
        if on and _setpoint_ok(status, boost_setpoint_c):
            return _decision(
                "leave",
                reason=(
                    f"Room {room:.1f}C < maintain {maintain_c:.1f}C; "
                    "price low and already heating"
                ),
                reasons=reasons + ["already_heating"],
            )
        return _heat(
            room,
            boost_setpoint_c,
            reason=(
                f"Room {room:.1f}C < maintain {maintain_c:.1f}C and price is low; "
                f"boost to {boost_setpoint_c:.1f}C"
            ),
            reasons=reasons,
        )

    # Price high/mid/unknown in the maintain band: do not heat.
    if on:
        # If we are already running from a previous cheap/floor hour, keep
        # running until maintain — unless price is high, then prefer off
        # after min-on (already checked above).
        if price_band == "high":
            return _decision(
                "off",
                power="off",
                reason=(
                    f"Price is high and room {room:.1f}C is above floor "
                    f"{floor_c:.1f}C; turn off"
                ),
                reasons=reasons + ["price_high_stop"],
            )
        return _decision(
            "leave",
            reason=(
                f"Room {room:.1f}C still below maintain {maintain_c:.1f}C; "
                "leaving current heat run until maintain"
            ),
            reasons=reasons + ["continue_existing_heat"],
        )

    return _decision(
        "leave",
        reason=(
            f"Room {room:.1f}C is between floor {floor_c:.1f}C and maintain "
            f"{maintain_c:.1f}C but price band is {price_band}; staying off"
        ),
        reasons=reasons + ["no_heat"],
    )


def _price_band(
    price: float | None, *, low_below: float, high_above: float
) -> str:
    if price is None:
        return "unknown"
    if price <= low_below:
        return "low"
    if price >= high_above:
        return "high"
    return "mid"


def _heat(
    room: float, boost_setpoint_c: float, *, reason: str, reasons: list[str]
) -> dict[str, Any]:
    return _decision(
        "heat",
        power="on",
        mode="heat",
        target_temp_c=boost_setpoint_c,
        reason=reason,
        reasons=reasons,
    )


def _decision(
    action: str,
    *,
    reason: str,
    reasons: list[str],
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
        )
    if (not on) and want_on and last_mode_change_minutes_ago < min_off_minutes:
        return _decision(
            "leave",
            reason=(
                f"Unit turned off only ~{last_mode_change_minutes_ago} min ago; "
                f"waiting (min off {min_off_minutes} min)"
            ),
            reasons=tagged + ["min_off_guard"],
        )
    return None


def _fmt(value: float | None) -> str:
    return "None" if value is None else f"{value:.1f}C"
