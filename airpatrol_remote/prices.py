"""Swedish spot-price helpers (elprisetjustnu.se)."""

from __future__ import annotations

from datetime import datetime, timedelta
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
    low_percentile: float = 50.0,
    high_percentile: float = 50.0,
) -> dict[str, Any]:
    """Return current spot + low/high band relative to the last 24 hours."""
    area = area.upper().strip()
    if area not in {"SE1", "SE2", "SE3", "SE4"}:
        raise ValueError(f"price area must be SE1–SE4, got {area!r}")
    if not 0 <= low_percentile <= high_percentile <= 100:
        raise ValueError("need 0 <= low_percentile <= high_percentile <= 100")

    when = now.astimezone(STOCKHOLM) if now else datetime.now(STOCKHOLM)
    window_start = when - timedelta(hours=24)

    slots = await _load_slots(session, area, when.date())
    yesterday = when.date() - timedelta(days=1)
    slots = await _load_slots(session, area, yesterday) + slots

    window = [
        s
        for s in slots
        if _overlaps_window(
            datetime.fromisoformat(s["time_start"]),
            datetime.fromisoformat(s["time_end"]),
            window_start,
            when,
        )
    ]
    if not window:
        raise RuntimeError(f"No electricity prices in the last 24h for {area}")

    current = _slot_for(when, slots)
    current_price = float(current["SEK_per_kWh"])
    prices = [float(s["SEK_per_kWh"]) for s in window]
    low_threshold = _percentile(prices, low_percentile)
    high_threshold = _percentile(prices, high_percentile)
    band = _band(current_price, low_threshold, high_threshold)

    return {
        "area": area,
        "sek_per_kwh": current_price,
        "band": band,
        "time_start": current.get("time_start"),
        "time_end": current.get("time_end"),
        "window_hours": 24,
        "window_slots": len(prices),
        "window_min": min(prices),
        "window_max": max(prices),
        "window_median": _percentile(prices, 50),
        "low_percentile": low_percentile,
        "high_percentile": high_percentile,
        "low_threshold_sek": low_threshold,
        "high_threshold_sek": high_threshold,
        "source": "elprisetjustnu.se",
        "note": "spot excl. moms/nät/påslag; low/high vs last 24h",
    }


def classify_price_band(
    price_sek_per_kwh: float,
    window_prices_sek: list[float],
    *,
    low_percentile: float = 50.0,
    high_percentile: float = 50.0,
) -> dict[str, Any]:
    """Classify a price against an explicit 24h window (for tests / overrides)."""
    if not window_prices_sek:
        raise ValueError("window_prices_sek must not be empty")
    if not 0 <= low_percentile <= high_percentile <= 100:
        raise ValueError("need 0 <= low_percentile <= high_percentile <= 100")
    low_threshold = _percentile(window_prices_sek, low_percentile)
    high_threshold = _percentile(window_prices_sek, high_percentile)
    band = _band(price_sek_per_kwh, low_threshold, high_threshold)
    return {
        "band": band,
        "low_threshold_sek": low_threshold,
        "high_threshold_sek": high_threshold,
        "window_median": _percentile(window_prices_sek, 50),
        "window_min": min(window_prices_sek),
        "window_max": max(window_prices_sek),
    }


async def _load_slots(
    session: ClientSession, area: str, day
) -> list[dict[str, Any]]:
    url = (
        f"https://www.elprisetjustnu.se/api/v1/prices/"
        f"{day:%Y}/{day:%m-%d}_{area}.json"
    )
    async with session.get(
        url, headers={"User-Agent": _USER_AGENT, "Accept": "application/json"}
    ) as resp:
        if resp.status == 404:
            return []
        if resp.status != 200:
            text = await resp.text()
            raise RuntimeError(
                f"Failed to fetch electricity prices ({resp.status}): {text[:200]}"
            )
        data = await resp.json()
    return list(data or [])


def _overlaps_window(
    start: datetime, end: datetime, window_start: datetime, window_end: datetime
) -> bool:
    start_local = start.astimezone(STOCKHOLM)
    end_local = end.astimezone(STOCKHOLM)
    return start_local < window_end and end_local > window_start


def _band(price: float, low_threshold: float, high_threshold: float) -> str:
    if price <= low_threshold:
        return "low"
    if price >= high_threshold:
        return "high"
    return "mid"


def _slot_for(when: datetime, slots: list[dict[str, Any]]) -> dict[str, Any]:
    dated: list[tuple[datetime, datetime, dict[str, Any]]] = []
    for slot in slots:
        start = datetime.fromisoformat(slot["time_start"])
        end = datetime.fromisoformat(slot["time_end"])
        dated.append((start, end, slot))
    if not dated:
        raise RuntimeError("No price slots available")
    dated.sort(key=lambda x: x[0])
    local = when.astimezone(dated[0][0].tzinfo)
    for start, end, slot in dated:
        if start <= local < end:
            return slot
    chosen = dated[0][2]
    for start, _end, slot in dated:
        if start <= local:
            chosen = slot
        else:
            break
    return chosen


def _percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("values must not be empty")
    if pct <= 0:
        return ordered[0]
    if pct >= 100:
        return ordered[-1]
    # Nearest-rank style on sorted sample
    rank = (len(ordered) - 1) * (pct / 100.0)
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    frac = rank - low
    return ordered[low] * (1 - frac) + ordered[high] * frac
