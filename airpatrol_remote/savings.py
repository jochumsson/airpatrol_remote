"""Daily savings vs always-on boost heating."""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from aiohttp import ClientSession

from .prices import STOCKHOLM, _load_slots

DEFAULT_PUMP_KW = 1.0
# Approximate add-on on top of Nord Pool spot: moms + nät/transfer (SEK/kWh).
DEFAULT_PRICE_SURCHARGE_SEK = 0.8
SAVINGS_FIELDS = [
    "day",
    "computed_at_stockholm",
    "price_area",
    "pump_kw",
    "price_surcharge_sek",
    "hours_total",
    "hours_on",
    "hours_off",
    "baseline_sek",
    "actual_sek",
    "saved_sek",
    "saved_pct",
    "baseline_price_hours",
    "actual_price_hours",
    "note",
]


async def maybe_compute_previous_day_savings(
    session: ClientSession,
    *,
    docs_dir: Path,
    state: dict[str, Any],
    price_area: str = "SE3",
    pump_kw: float = DEFAULT_PUMP_KW,
    price_surcharge_sek: float = DEFAULT_PRICE_SURCHARGE_SEK,
    now: datetime | None = None,
    force_day: date | None = None,
) -> dict[str, Any] | None:
    """At Stockholm midnight (or force_day), compute yesterday's savings once."""
    current = now.astimezone(STOCKHOLM) if now else datetime.now(STOCKHOLM)
    if force_day is not None:
        target = force_day
    else:
        if current.hour != 0:
            return None
        target = (current - timedelta(days=1)).date()

    if str(state.get("last_daily_savings_day")) == target.isoformat() and force_day is None:
        return None
    if _savings_day_exists(docs_dir / "savings.csv", target) and force_day is None:
        state["last_daily_savings_day"] = target.isoformat()
        return None

    result = await compute_day_savings(
        session,
        day=target,
        docs_dir=docs_dir,
        price_area=price_area,
        pump_kw=pump_kw,
        price_surcharge_sek=price_surcharge_sek,
        now=current,
    )
    state["last_daily_savings_day"] = target.isoformat()
    return result


async def compute_day_savings(
    session: ClientSession,
    *,
    day: date,
    docs_dir: Path,
    price_area: str = "SE3",
    pump_kw: float = DEFAULT_PUMP_KW,
    price_surcharge_sek: float = DEFAULT_PRICE_SURCHARGE_SEK,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Compare always-on boost cost vs actual on-time using history + spot prices.

    Percentage savings cancel out ``pump_kw`` (same assumed draw when on).
    SEK values use ``(spot + surcharge) * pump_kw``; surcharge approximates
    moms + nät/transfer (default +0.8 SEK/kWh).
    """
    if pump_kw <= 0:
        raise ValueError("pump_kw must be > 0")
    if price_surcharge_sek < 0:
        raise ValueError("price_surcharge_sek must be >= 0")

    area = price_area.upper().strip()
    slots = await _load_slots(session, area, day)
    if not slots:
        raise RuntimeError(f"No spot prices for {day} {area}")

    history = _read_history_csv(docs_dir / "history.csv")
    events = _on_off_events(history)
    totals = summarize_savings_from_slots(
        slots,
        events,
        pump_kw=pump_kw,
        price_surcharge_sek=price_surcharge_sek,
    )

    current = now.astimezone(STOCKHOLM) if now else datetime.now(STOCKHOLM)
    row = {
        "day": day.isoformat(),
        "computed_at_stockholm": current.strftime("%Y-%m-%d %H:%M:%S %Z"),
        "price_area": area,
        "pump_kw": pump_kw,
        "price_surcharge_sek": price_surcharge_sek,
        **totals,
        "note": (
            "baseline=always-on at boost; actual=on-time from decide history; "
            f"SEK uses pump_kw * (spot + {price_surcharge_sek} moms/nät approx); "
            "% is independent of pump_kw"
        ),
    }
    _append_savings(docs_dir / "savings.csv", row)
    return row


def summarize_savings_from_slots(
    slots: list[dict[str, Any]],
    events: list[tuple[datetime, bool]],
    *,
    pump_kw: float,
    price_surcharge_sek: float = DEFAULT_PRICE_SURCHARGE_SEK,
) -> dict[str, Any]:
    baseline_price_hours = 0.0
    actual_price_hours = 0.0
    hours_total = 0.0
    hours_on = 0.0

    for slot in slots:
        start = datetime.fromisoformat(slot["time_start"]).astimezone(STOCKHOLM)
        end = datetime.fromisoformat(slot["time_end"]).astimezone(STOCKHOLM)
        hours = max(0.0, (end - start).total_seconds() / 3600.0)
        price = float(slot["SEK_per_kWh"]) + float(price_surcharge_sek)
        on = _was_on_at(events, start)
        baseline_price_hours += price * hours
        hours_total += hours
        if on:
            actual_price_hours += price * hours
            hours_on += hours

    hours_off = max(0.0, hours_total - hours_on)
    baseline_sek = baseline_price_hours * pump_kw
    actual_sek = actual_price_hours * pump_kw
    saved_sek = baseline_sek - actual_sek
    saved_pct = (saved_sek / baseline_sek * 100.0) if baseline_sek > 0 else 0.0
    return {
        "hours_total": round(hours_total, 3),
        "hours_on": round(hours_on, 3),
        "hours_off": round(hours_off, 3),
        "baseline_sek": round(baseline_sek, 2),
        "actual_sek": round(actual_sek, 2),
        "saved_sek": round(saved_sek, 2),
        "saved_pct": round(saved_pct, 1),
        "baseline_price_hours": round(baseline_price_hours, 4),
        "actual_price_hours": round(actual_price_hours, 4),
    }


def _on_off_events(history_rows: list[dict[str, str]]) -> list[tuple[datetime, bool]]:
    events: list[tuple[datetime, bool]] = []
    for row in history_rows:
        ts = _parse_ts(row.get("ts_utc") or row.get("ts_stockholm"))
        if ts is None:
            continue
        mode = (row.get("mode") or "").strip().lower()
        action = (row.get("action") or "").strip().lower()
        # Prefer explicit mode; fall back to action just applied.
        if mode in {"heat", "cool"}:
            on = True
        elif mode == "off":
            on = False
        elif action == "heat":
            on = True
        elif action == "off":
            on = False
        else:
            continue
        events.append((ts.astimezone(STOCKHOLM), on))
    events.sort(key=lambda x: x[0])
    return events


def _was_on_at(events: list[tuple[datetime, bool]], when: datetime) -> bool:
    """Last known mode at or before ``when``; default off if unknown."""
    on = False
    for ts, flag in events:
        if ts <= when:
            on = flag
        else:
            break
    return on


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.strip()
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S %Z",
        "%Y-%m-%d %H:%M:%S CET",
        "%Y-%m-%d %H:%M:%S CEST",
    ):
        try:
            dt = datetime.strptime(text, fmt)
            return dt.replace(tzinfo=STOCKHOLM)
        except ValueError:
            continue
    return None


def _read_history_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        return [dict(row) for row in csv.DictReader(fh)]


def _savings_day_exists(path: Path, day: date) -> bool:
    if not path.exists():
        return False
    with path.open("r", encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("day") == day.isoformat():
                return True
    return False


def _append_savings(path: Path, row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing: list[dict[str, str]] = []
    if path.exists():
        with path.open("r", encoding="utf-8", newline="") as fh:
            existing = [dict(r) for r in csv.DictReader(fh)]
    # Replace same day if recomputed.
    existing = [r for r in existing if r.get("day") != row["day"]]
    existing.insert(0, {k: row.get(k, "") for k in SAVINGS_FIELDS})
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=SAVINGS_FIELDS)
        writer.writeheader()
        writer.writerows(existing)
