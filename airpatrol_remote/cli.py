"""CLI entrypoints for status, set, and decide."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from aiohttp import ClientSession
from dotenv import load_dotenv

from .client import UNIT_MIN_SETPOINT_C, connect, get_status, set_climate
from .decide import (
    DEFAULT_MIN_OFF_MINUTES,
    DEFAULT_MIN_ON_MINUTES,
    decide_action,
)
from .prices import fetch_current_spot_sek
from .report import ensure_docs, publish_docs, record_decision
from .savings import (
    DEFAULT_PRICE_SURCHARGE_SEK,
    DEFAULT_PUMP_KW,
    maybe_compute_previous_day_savings,
)
from .state import load_state, minutes_since, save_state
from .thermal import DEFAULT_HEAT_RISE_C_PER_HOUR, apply_decision_to_state
from .weather import (
    DEFAULT_FACILITY_NAME,
    DEFAULT_LAT,
    DEFAULT_LON,
    facility_name,
    fetch_outdoor_weather,
)


def _env(name: str, default: str | None = None) -> str | None:
    """Read env var; treat missing/blank (GitHub Actions empty secrets) as unset."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = raw.strip()
    return text if text else default


def _env_float(name: str, default: float | None = None) -> float | None:
    raw = _env(name)
    if raw is None:
        return default
    return float(raw)


def _credentials() -> tuple[str, str]:
    email = _env("AIRPATROL_EMAIL", "") or ""
    password = _env("AIRPATROL_PASSWORD", "") or ""
    if not email or not password:
        raise SystemExit(
            "Set AIRPATROL_EMAIL and AIRPATROL_PASSWORD "
            "(see .env.example). Do not commit real credentials."
        )
    return email, password


def _unit_id(explicit: str | None) -> str | None:
    return (explicit or _env("AIRPATROL_UNIT_ID") or "").strip() or None


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


async def _cmd_status(unit_id: str | None) -> int:
    email, password = _credentials()
    async with ClientSession() as session:
        api = await connect(session, email, password)
        status = await get_status(api, unit_id)
    _print_json({"units": status})
    return 0


async def _cmd_set(args: argparse.Namespace) -> int:
    email, password = _credentials()
    unit_id = _unit_id(args.unit_id)
    if not unit_id:
        raise SystemExit("Pass --unit-id or set AIRPATROL_UNIT_ID")

    async with ClientSession() as session:
        api = await connect(session, email, password)
        result = await set_climate(
            api,
            unit_id,
            power=args.power,
            mode=args.mode,
            target_temp_c=args.temp,
            fan_speed=args.fan,
            swing=args.swing,
            dry_run=args.dry_run,
        )
    _print_json(result)
    return 0


async def _cmd_decide(args: argparse.Namespace) -> int:
    email, password = _credentials()
    unit_id = _unit_id(args.unit_id)
    price_info: dict[str, Any] | None = None
    price = args.price
    price_band = args.price_band
    state_path = Path(args.state_path)
    state = load_state(state_path)

    async with ClientSession() as session:
        if price_band is None and not args.no_fetch_price:
            price_info = await fetch_current_spot_sek(
                session,
                area=args.price_area,
                low_percentile=args.price_low_percentile,
                high_percentile=args.price_high_percentile,
            )
            price_band = str(price_info["band"])
            if price is None:
                price = float(price_info["sek_per_kwh"])
        if price_band is None:
            price_band = "unknown"

        api = await connect(session, email, password)
        units = await get_status(api, unit_id)
        if not units:
            raise SystemExit("No AirPatrol units found on this account")
        if len(units) > 1 and not unit_id:
            raise SystemExit(
                "Multiple units found; pass --unit-id or set AIRPATROL_UNIT_ID"
            )
        unit = units[0]

        last_change = args.last_change_minutes_ago
        if last_change is None:
            last_change = minutes_since(state.get("last_change_at"))

        decision = decide_action(
            unit,
            price_band=price_band,
            price_sek_per_kwh=price,
            floor_c=args.floor,
            maintain_c=args.maintain,
            reheat_c=args.reheat,
            boost_setpoint_c=args.boost_temp,
            min_on_minutes=args.min_on_minutes,
            min_off_minutes=args.min_off_minutes,
            last_mode_change_minutes_ago=last_change,
            state=state,
            heat_rise_c_per_hour=args.heat_rise_per_hour,
        )

        applied: dict[str, Any] | None = None
        did_apply = False
        if args.apply and decision["action"] != "leave":
            applied = await set_climate(
                api,
                unit["unit_id"],
                power=decision.get("power"),
                mode=decision.get("mode"),
                target_temp_c=decision.get("target_temp_c"),
                dry_run=args.dry_run,
            )
            did_apply = not args.dry_run

        thermal = decision.get("thermal") or {}
        # Start from thermal-updated anchors, then record apply transitions.
        merged = {**state, **(thermal.get("state") or {})}
        new_state = apply_decision_to_state(
            merged,
            unit_id=unit["unit_id"],
            decision=decision,
            thermal=thermal,
            applied=did_apply,
            sensor_c=unit.get("room_temp_c"),
        )
        saved = save_state(new_state, state_path)

        report_info: dict[str, Any] | None = None
        savings_info: dict[str, Any] | None = None
        publish_info: dict[str, Any] | None = None
        weather_info: dict[str, Any] | None = None
        docs_dir = Path(args.docs_dir)
        if not args.no_record_report:
            if not args.no_fetch_weather:
                weather_info = await fetch_outdoor_weather(
                    session,
                    latitude=args.weather_lat,
                    longitude=args.weather_lon,
                    name=args.facility_name or facility_name(),
                )
            price_for_report = {
                **(price_info or {}),
                "sek_per_kwh": price,
                "band": price_band,
            }
            report_info = record_decision(
                status=unit,
                decision=decision,
                price=price_for_report,
                applied=applied,
                dry_run=bool(args.dry_run),
                docs_dir=docs_dir,
                weather=weather_info,
            )

        force_day = None
        if args.force_daily_savings:
            from datetime import date as date_cls

            force_day = date_cls.fromisoformat(args.force_daily_savings)

        if not args.no_daily_savings:
            savings_info = await maybe_compute_previous_day_savings(
                session,
                docs_dir=docs_dir,
                state=new_state,
                price_area=args.price_area,
                pump_kw=args.pump_kw,
                price_surcharge_sek=args.price_surcharge,
                force_day=force_day,
            )
            if savings_info is not None:
                saved = save_state(new_state, state_path)
                ensure_docs(docs_dir)

        if args.publish_report:
            publish_info = publish_docs(docs_dir)

    _print_json(
        {
            "status": unit,
            "price": price_info
            or ({"sek_per_kwh": price, "source": "cli"} if price is not None else None),
            "decision": decision,
            "applied": applied,
            "state_path": str(saved),
            "state": new_state,
            "report": report_info,
            "weather": weather_info,
            "daily_savings": savings_info,
            "publish": publish_info,
        }
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="airpatrol_remote",
        description="Read and control AirPatrol WiFi units via the cloud API",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="Print current unit status as JSON")
    status.add_argument("--unit-id", help="Limit output to one unit id")

    set_p = sub.add_parser("set", help="Change mode / temperature / fan / swing")
    set_p.add_argument("--unit-id", help="Unit id (or AIRPATROL_UNIT_ID)")
    set_p.add_argument("--power", choices=["on", "off"])
    set_p.add_argument("--mode", choices=["heat", "cool"])
    set_p.add_argument(
        "--temp",
        type=float,
        help=f"Target temperature °C ({UNIT_MIN_SETPOINT_C:.0f}–30)",
    )
    set_p.add_argument("--fan", choices=["min", "max", "auto"])
    set_p.add_argument("--swing", choices=["on", "off"])
    set_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show payload without sending a command",
    )

    decide = sub.add_parser(
        "decide",
        help=(
            "Hourly policy: keep above --floor; when price is low, start heat "
            "only below --reheat and run until --maintain (hysteresis); "
            "stay off when price is high unless below floor (optional apply)"
        ),
    )
    decide.add_argument("--unit-id", help="Unit id (or AIRPATROL_UNIT_ID)")
    decide.add_argument(
        "--price",
        type=float,
        default=None,
        help="Override current spot SEK/kWh for logging/tests (band still from 24h)",
    )
    decide.add_argument(
        "--price-band",
        choices=["low", "mid", "high", "unknown"],
        default=None,
        help="Override relative band (otherwise computed vs last 24h)",
    )
    decide.add_argument(
        "--price-area",
        default=_env("AIRPATROL_PRICE_AREA", "SE3"),
        help="Nord Pool area SE1–SE4 when auto-fetching price (default SE3)",
    )
    decide.add_argument(
        "--price-low-percentile",
        type=float,
        default=50.0,
        help="Current price <= this percentile of last 24h => low (default 50)",
    )
    decide.add_argument(
        "--price-high-percentile",
        type=float,
        default=50.0,
        help="Current price >= this percentile of last 24h => high (default 50)",
    )
    decide.add_argument(
        "--no-fetch-price",
        action="store_true",
        help="Do not auto-fetch 24h prices (band becomes unknown unless --price-band)",
    )
    decide.add_argument(
        "--floor",
        type=float,
        default=_env_float("AIRPATROL_FLOOR_C", 9.0),
        help="Hard indoor floor °C — heat even if price is high (default 9)",
    )
    decide.add_argument(
        "--maintain",
        type=float,
        default=_env_float("AIRPATROL_MAINTAIN_C", 14.0),
        help=(
            "Hysteresis upper °C — turn heat off at/above this "
            "(default 14; env AIRPATROL_MAINTAIN_C)"
        ),
    )
    decide.add_argument(
        "--reheat",
        type=float,
        default=_env_float("AIRPATROL_REHEAT_C"),
        help=(
            "Hysteresis lower °C — start a new low-price boost only below this "
            "(default maintain−2 when unset; env AIRPATROL_REHEAT_C). "
            "Set independently of --maintain."
        ),
    )
    decide.add_argument(
        "--boost-temp",
        type=float,
        default=20.0,
        help=(
            f"Setpoint sent when heating (default 20, min {UNIT_MIN_SETPOINT_C:.0f}; "
            "unit cannot hold 14°C as a setpoint)"
        ),
    )
    decide.add_argument(
        "--heat-rise-per-hour",
        type=float,
        default=DEFAULT_HEAT_RISE_C_PER_HOUR,
        help=(
            "Estimated house warm-up °C/hour while heating "
            f"(default {DEFAULT_HEAT_RISE_C_PER_HOUR} for ~30 m²)"
        ),
    )
    decide.add_argument(
        "--state-path",
        default=_env("AIRPATROL_STATE_PATH", "docs/controller_state.json"),
        help=(
            "JSON file for trusted temp / heat-run timing "
            "(default docs/controller_state.json so Cursor/Actions persist on main)"
        ),
    )
    decide.add_argument(
        "--min-on-minutes",
        type=int,
        default=int(
            _env("AIRPATROL_MIN_ON_MINUTES", str(DEFAULT_MIN_ON_MINUTES))
            or DEFAULT_MIN_ON_MINUTES
        ),
        help=(
            "Avoid turning off sooner than this after a change "
            f"(default {DEFAULT_MIN_ON_MINUTES}; ~2 hourly cycles)"
        ),
    )
    decide.add_argument(
        "--min-off-minutes",
        type=int,
        default=int(
            _env("AIRPATROL_MIN_OFF_MINUTES", str(DEFAULT_MIN_OFF_MINUTES))
            or DEFAULT_MIN_OFF_MINUTES
        ),
        help=(
            "Avoid turning on sooner than this after a change "
            f"(default {DEFAULT_MIN_OFF_MINUTES}; ~2 hourly cycles)"
        ),
    )
    decide.add_argument(
        "--last-change-minutes-ago",
        type=int,
        default=None,
        help="Minutes since last mode change (for short-cycle protection)",
    )
    decide.add_argument(
        "--apply",
        action="store_true",
        help="Apply the decision via the AirPatrol API",
    )
    decide.add_argument(
        "--dry-run",
        action="store_true",
        help="With --apply, show the command without sending it",
    )
    decide.add_argument(
        "--docs-dir",
        default=_env("AIRPATROL_DOCS_DIR", "docs"),
        help="Directory for the public decision report (default docs/)",
    )
    decide.add_argument(
        "--no-record-report",
        action="store_true",
        help="Do not append this run to docs/history.csv",
    )
    decide.add_argument(
        "--no-fetch-weather",
        action="store_true",
        help="Skip Open-Meteo outdoor weather when recording history",
    )
    decide.add_argument(
        "--facility-name",
        default=_env("AIRPATROL_FACILITY_NAME", DEFAULT_FACILITY_NAME),
        help=(
            "Human-readable facility location for weather "
            f"(default {DEFAULT_FACILITY_NAME!r})"
        ),
    )
    decide.add_argument(
        "--weather-lat",
        type=float,
        default=_env_float("AIRPATROL_LAT", DEFAULT_LAT),
        help=f"Latitude for outdoor weather (default {DEFAULT_LAT}, Raggarön)",
    )
    decide.add_argument(
        "--weather-lon",
        type=float,
        default=_env_float("AIRPATROL_LON", DEFAULT_LON),
        help=f"Longitude for outdoor weather (default {DEFAULT_LON}, Raggarön)",
    )
    decide.add_argument(
        "--publish-report",
        action="store_true",
        help="git commit + push docs/ so GitHub Pages can serve the HTML report",
    )
    decide.add_argument(
        "--pump-kw",
        type=float,
        default=_env_float("AIRPATROL_PUMP_KW", DEFAULT_PUMP_KW),
        help=(
            "Assumed electrical draw kW while heating, for SEK savings estimates "
            f"(default {DEFAULT_PUMP_KW}; %% savings do not depend on this)"
        ),
    )
    decide.add_argument(
        "--price-surcharge",
        type=float,
        default=_env_float(
            "AIRPATROL_PRICE_SURCHARGE_SEK", DEFAULT_PRICE_SURCHARGE_SEK
        ),
        help=(
            "Added to spot SEK/kWh for savings (moms + nät/transfer approx; "
            f"default {DEFAULT_PRICE_SURCHARGE_SEK})"
        ),
    )
    decide.add_argument(
        "--no-daily-savings",
        action="store_true",
        help="Skip midnight previous-day savings calculation",
    )
    decide.add_argument(
        "--force-daily-savings",
        metavar="YYYY-MM-DD",
        default=None,
        help="Compute/overwrite daily savings for this date (testing)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "status":
            return asyncio.run(_cmd_status(_unit_id(args.unit_id)))
        if args.command == "set":
            return asyncio.run(_cmd_set(args))
        if args.command == "decide":
            return asyncio.run(_cmd_decide(args))
    except Exception as exc:  # noqa: BLE001 - CLI surface
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    parser.error(f"Unknown command {args.command}")
    return 2
