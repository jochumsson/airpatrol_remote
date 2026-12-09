"""Swedish spot-price helpers (elprisetjustnu.se)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import ClientSession

STOCKHOLM = ZoneInfo("Europe/Stockholm")
_USER_AGENT = "airpatrol_remote/0.1 (+personal heat controller)"


async def fetch_current_spot_sek(
    session: ClientSession,
    *,
    area: str = "SE3",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return current SEK/kWh spot for a bidding area (excl. moms/påslag)."""
    area = area.upper().strip()
    if area not in {"SE1", "SE2", "SE3", "SE4"}:
        raise ValueError(f"price area must be SE1–SE4, got {area!r}")

    when = now.astimezone(STOCKHOLM) if now else datetime.now(STOCKHOLM)
    url = (
        f"https://www.elprisetjustnu.se/api/v1/prices/"
        f"{when:%Y}/{when:%m-%d}_{area}.json"
    )
    async with session.get(
        url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"}
    ) as resp:
        if resp.status != 200:
            text = await resp.text()
            raise RuntimeError(
                f"Failed to fetch electricity prices ({resp.status}): {text[:200]}"
            )
        slots: list[dict[str, Any]] = await resp.json()

    if not slots:
        raise RuntimeError(f"No electricity prices returned for {area} on {when:%Y-%m-%d}")

    current = _slot_for(when, slots)
    prices = [float(s["SEK_per_kWh"]) for s in slots if "SEK_per_kWh" in s]
    current_price = float(current["SEK_per_kWh"])
    return {
        "area": area,
        "sek_per_kwh": current_price,
        "time_start": current.get("time_start"),
        "time_end": current.get("time_end"),
        "day_min": min(prices),
        "day_max": max(prices),
        "day_median": _median(prices),
        "source": "elprisetjustnu.se",
        "note": "spot excl. moms/nät/påslag",
    }


def _slot_for(when: datetime, slots: list[dict[str, Any]]) -> dict[str, Any]:
    dated: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for slot in slots:
        start = datetime.fromisoformat(slot["time_start"])
        end = datetime.fromisoformat(slot["time_end"])
        dated.append((start, end, slot))
    dated.sort(key=lambda x: x[0])
    local = when.astimezone(dated[0][0].tzinfo)
    for start, end, slot in dated:
        if start <= local < end:
            return slot
    # Fallback: last slot that has already started
    chosen = dated[0][2]
    for start, _end, slot in dated:
        if start <= local:
            chosen = slot
        else:
            break
    return chosen


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2
