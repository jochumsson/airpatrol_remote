"""Simple heat / leave / off policy for scheduled checks.

This is a starting point for cost testing Automations. Tune thresholds
before relying on --apply in production. Defrost is not exposed clearly
by the public reverse-engineered API; we avoid rapid cycling as a proxy.
"""

from __future__ import annotations

from typing import Any


def decide_action(
    status: dict[str, Any],
    *,
    price_sek_per_kwh: float | None = None,
    min_on_minutes: int = 45,
    min_off_minutes: int = 30,
    target_temp_c: float = 20.0,
    heat_below_c: float = 18.0,
    last_mode_change_minutes_ago: int | None = None,
    expensive_above_sek: float = 1.5,
) -> dict[str, Any]:
    """Return a decision dict: action leave|heat|off plus optional set fields."""
    room = status.get("room_temp_c")
    mode = status.get("mode") or "off"
    reasons: list[str] = []

    if room is None:
        return {
            "action": "leave",
            "reason": "No room temperature available; refusing to change state",
            "reasons": ["missing_room_temp"],
        }

    want_heat = room < heat_below_c
    reasons.append(
        f"room_temp={room:.1f}C heat_below={heat_below_c:.1f}C want_heat={want_heat}"
    )

    if price_sek_per_kwh is not None:
        reasons.append(f"price={price_sek_per_kwh:.3f} SEK/kWh")
        if price_sek_per_kwh >= expensive_above_sek and want_heat:
            # Still heat if clearly cold, but note price pressure.
            if room >= heat_below_c - 1.0:
                return {
                    "action": "leave" if mode == "off" else "off",
                    "power": "off" if mode != "off" else None,
                    "reason": (
                        f"Price {price_sek_per_kwh:.2f} SEK/kWh is high and room "
                        f"{room:.1f}C is only mildly below threshold"
                    ),
                    "reasons": reasons + ["expensive_price"],
                }
            reasons.append("expensive_but_cold_enough_to_heat")

    # Short-cycle / circulation protection when last change time is known.
    if last_mode_change_minutes_ago is not None:
        reasons.append(f"minutes_since_change={last_mode_change_minutes_ago}")
        if mode != "off" and not want_heat:
            if last_mode_change_minutes_ago < min_on_minutes:
                return {
                    "action": "leave",
                    "reason": (
                        f"Unit has only been on ~{last_mode_change_minutes_ago} min; "
                        f"keeping heat to avoid short cycling (min {min_on_minutes} min)"
                    ),
                    "reasons": reasons + ["min_on_guard", "defrost_proxy"],
                }
        if mode == "off" and want_heat:
            if last_mode_change_minutes_ago < min_off_minutes:
                return {
                    "action": "leave",
                    "reason": (
                        f"Unit turned off only ~{last_mode_change_minutes_ago} min ago; "
                        f"waiting (min off {min_off_minutes} min) before reheating"
                    ),
                    "reasons": reasons + ["min_off_guard", "defrost_proxy"],
                }

    if want_heat:
        if mode == "heat":
            current_target = status.get("target_temp_c")
            if current_target is not None and abs(current_target - target_temp_c) < 0.2:
                return {
                    "action": "leave",
                    "reason": f"Already heating at ~{current_target:.1f}C",
                    "reasons": reasons + ["already_heating"],
                }
        return {
            "action": "heat",
            "power": "on",
            "mode": "heat",
            "target_temp_c": target_temp_c,
            "reason": f"Room {room:.1f}C < {heat_below_c:.1f}C; heat to {target_temp_c:.1f}C",
            "reasons": reasons,
        }

    if mode != "off":
        return {
            "action": "off",
            "power": "off",
            "reason": f"Room {room:.1f}C >= {heat_below_c:.1f}C; turn off",
            "reasons": reasons,
        }

    return {
        "action": "leave",
        "reason": f"Room {room:.1f}C is fine and unit is already off",
        "reasons": reasons,
    }
