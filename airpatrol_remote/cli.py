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
from .config import default_config_path, load_config
from .decide import decide_action
from .prices import fetch_current_spot_sek
from .report import ensure_docs, publish_docs, record_decision
from .savings import maybe_compute_previous_day_savings
from .state import load_state, minutes_since, save_state
from .thermal import apply_decision_to_state
from .weather import fetch_outdoor_weather


def _env(name: str, default: str | None = None) -> str | None:
    """Read env var; treat missing/blank (GitHub Actions empty secrets) as unset."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    text = raw.strip()
    return text if text else default


def _credentials() -> tuple[str, str]:
    email = _env("AIRPATROL_EMAIL", "") or ""
    password = _env("AIRPATROL_PASSWORD", "") or ""
    if not email or not password:
        raise SystemExit(
            "Set AIRPATROL_EMAIL and AIRPATROL_PASSWORD "
            "(see .env.example). Do not commit real credentials."
        )
    return email, password


def _unit_id(explicit: str | None, cfg: dict[str, Any]) -> str | None:
    if explicit is not None and str(explicit).strip():
        return str(explicit).strip()
    configured = cfg.get("unit_id")
    if configured is not None and str(configured).strip():
        return str(configured).strip()
    return None


def _print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def _parse_args(argv: list[str] | None) -> tuple[argparse.Namespace, dict[str, Any]]:
    """Load config first so argparse defaults mirror airpatrol.config.json."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument(
        "--config",
        default=str(default_config_path()),
        help=argparse.SUPPRESS,
    )
    pre_args, _ = pre.parse_known_args(argv)
    cfg = load_config(pre_args.config)
    parser = build_parser(cfg)
    args = parser.parse_args(argv)
    args.config_path = str(Path(pre_args.config))
    return args, cfg


async def _cmd_status(unit_id: str | None) -> int:
    email, password = _credentials()
    async with ClientSession() as session:
        api = await connect(session, email, password)
        status = await get_status(api, unit_id)
    _print_json({"units": status})
    return 0


async def _cmd_set(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    email, password = _credentials()
    unit_id = _unit_id(args.unit_id, cfg)
    if not unit_id:
        raise SystemExit(
            "Pass --unit-id, set unit_id in airpatrol.config.json, "
            "or set AIRPATROL_UNIT_ID"
        )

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


async def _cmd_decide(args: argparse.Namespace, cfg: dict[str, Any]) -> int:
    email, password = _credentials()
    unit_id = _unit_id(args.unit_id, cfg)
    price_info: dict[str, Any] | None = None
    price = args.price
    price_band = args.price_band
    state_path = Path(args.state_path)
    state = load_state(state_path)

    # publish_docs reads AIRPATROL_REPORT_BRANCH; seed from config when unset.
    if not _env("AIRPATROL_REPORT_BRANCH") and cfg.get("report_branch"):
        os.environ["AIRPATROL_REPORT_BRANCH"] = str(cfg["report_branch"])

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
                "Multiple units found; set unit_id in airpatrol.config.json "
                "or pass --unit-id / AIRPATROL_UNIT_ID"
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
                    name=args.facility_name,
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
            "config_path": getattr(args, "config_path", None),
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


def build_parser(cfg: dict[str, Any] | None = None) -> argparse.ArgumentParser:
    cfg = cfg or load_config()
    parser = argparse.ArgumentParser(
        prog="airpatrol_remote",
        description=(
            "Read and control AirPatrol WiFi units via the cloud API. "
            "Non-secret defaults come from airpatrol.config.json "
            "(override with --config or CLI flags). Secrets stay in env."
        ),
    )
    parser.add_argument(
        "--config",
        default=str(default_config_path()),
        help="Path to non-secret JSON config (default airpatrol.config.json)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    status = sub.add_parser("status", help="Print current unit status as JSON")
    status.add_argument("--unit-id", help="Limit output to one unit id")

    set_p = sub.add_parser("set", help="Change mode / temperature / fan / swing")
    set_p.add_argument(
        "--unit-id",
        help="Unit id (or config unit_id / AIRPATROL_UNIT_ID)",
    )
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
            "Hourly policy from airpatrol.config.json: floor / reheat / maintain "
            "hysteresis; optional apply"
        ),
    )
    decide.add_argument(
        "--unit-id",
        help="Unit id (or config unit_id / AIRPATROL_UNIT_ID)",
    )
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
        default=cfg["price_area"],
        help=f"Nord Pool area SE1–SE4 (config default {cfg['price_area']!r})",
    )
    decide.add_argument(
        "--price-low-percentile",
        type=float,
        default=cfg["price_low_percentile"],
        help="Current price <= this percentile of last 24h => low",
    )
    decide.add_argument(
        "--price-high-percentile",
        type=float,
        default=cfg["price_high_percentile"],
        help="Current price >= this percentile of last 24h => high",
    )
    decide.add_argument(
        "--no-fetch-price",
        action="store_true",
        help="Do not auto-fetch 24h prices (band becomes unknown unless --price-band)",
    )
    decide.add_argument(
        "--floor",
        type=float,
        default=cfg["floor_c"],
        help=f"Hard indoor floor °C (config default {cfg['floor_c']})",
    )
    decide.add_argument(
        "--maintain",
        type=float,
        default=cfg["maintain_c"],
        help=(
            f"Hysteresis upper °C — turn heat off at/above this "
            f"(config default {cfg['maintain_c']})"
        ),
    )
    decide.add_argument(
        "--reheat",
        type=float,
        default=cfg["reheat_c"],
        help=(
            f"Hysteresis lower °C — start a new low-price boost only below this "
            f"(config default {cfg['reheat_c']})"
        ),
    )
    decide.add_argument(
        "--boost-temp",
        type=float,
        default=cfg["boost_temp_c"],
        help=(
            f"Setpoint sent when heating (config default {cfg['boost_temp_c']}, "
            f"min {UNIT_MIN_SETPOINT_C:.0f})"
        ),
    )
    decide.add_argument(
        "--heat-rise-per-hour",
        type=float,
        default=cfg["heat_rise_c_per_hour"],
        help=(
            "Estimated house warm-up °C/hour while heating "
            f"(config default {cfg['heat_rise_c_per_hour']})"
        ),
    )
    decide.add_argument(
        "--state-path",
        default=cfg["state_path"],
        help=(
            "JSON file for trusted temp / heat-run timing "
            f"(config default {cfg['state_path']!r})"
        ),
    )
    decide.add_argument(
        "--min-on-minutes",
        type=int,
        default=cfg["min_on_minutes"],
        help=(
            "Avoid turning off sooner than this after a change "
            f"(config default {cfg['min_on_minutes']})"
        ),
    )
    decide.add_argument(
        "--min-off-minutes",
        type=int,
        default=cfg["min_off_minutes"],
        help=(
            "Avoid turning on sooner than this after a change "
            f"(config default {cfg['min_off_minutes']})"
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
        default=cfg["docs_dir"],
        help=f"Directory for the public decision report (config default {cfg['docs_dir']!r})",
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
        default=cfg["facility_name"],
        help=f"Facility location for weather (config default {cfg['facility_name']!r})",
    )
    decide.add_argument(
        "--weather-lat",
        type=float,
        default=cfg["latitude"],
        help=f"Latitude for outdoor weather (config default {cfg['latitude']})",
    )
    decide.add_argument(
        "--weather-lon",
        type=float,
        default=cfg["longitude"],
        help=f"Longitude for outdoor weather (config default {cfg['longitude']})",
    )
    decide.add_argument(
        "--publish-report",
        action="store_true",
        help="git commit + push docs/ so GitHub Pages can serve the HTML report",
    )
    decide.add_argument(
        "--pump-kw",
        type=float,
        default=cfg["pump_kw"],
        help=(
            "Assumed electrical draw kW while heating, for SEK savings estimates "
            f"(config default {cfg['pump_kw']})"
        ),
    )
    decide.add_argument(
        "--price-surcharge",
        type=float,
        default=cfg["price_surcharge_sek"],
        help=(
            "Added to spot SEK/kWh for savings (moms + nät/transfer approx; "
            f"config default {cfg['price_surcharge_sek']})"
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
    args, cfg = _parse_args(argv)

    try:
        if args.command == "status":
            return asyncio.run(_cmd_status(_unit_id(args.unit_id, cfg)))
        if args.command == "set":
            return asyncio.run(_cmd_set(args, cfg))
        if args.command == "decide":
            return asyncio.run(_cmd_decide(args, cfg))
    except Exception as exc:  # noqa: BLE001 - CLI surface
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

    raise SystemExit(f"Unknown command {args.command}")
