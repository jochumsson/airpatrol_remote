"""CLI entrypoints for status, set, and decide."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any

from aiohttp import ClientSession
from dotenv import load_dotenv

from .client import connect, get_status, set_climate
from .decide import decide_action


def _credentials() -> tuple[str, str]:
    email = os.environ.get("AIRPATROL_EMAIL", "").strip()
    password = os.environ.get("AIRPATROL_PASSWORD", "").strip()
    if not email or not password:
        raise SystemExit(
            "Set AIRPATROL_EMAIL and AIRPATROL_PASSWORD "
            "(see .env.example). Do not commit real credentials."
        )
    return email, password


def _unit_id(explicit: str | None) -> str | None:
    return (explicit or os.environ.get("AIRPATROL_UNIT_ID") or "").strip() or None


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

    async with ClientSession() as session:
        api = await connect(session, email, password)
        units = await get_status(api, unit_id)
        if not units:
            raise SystemExit("No AirPatrol units found on this account")
        if len(units) > 1 and not unit_id:
            raise SystemExit(
                "Multiple units found; pass --unit-id or set AIRPATROL_UNIT_ID"
            )
        unit = units[0]
        decision = decide_action(
            unit,
            price_sek_per_kwh=args.price,
            min_on_minutes=args.min_on_minutes,
            min_off_minutes=args.min_off_minutes,
            target_temp_c=args.target_temp,
            heat_below_c=args.heat_below,
            last_mode_change_minutes_ago=args.last_change_minutes_ago,
        )

        applied: dict[str, Any] | None = None
        if args.apply and decision["action"] != "leave":
            applied = await set_climate(
                api,
                unit["unit_id"],
                power=decision.get("power"),
                mode=decision.get("mode"),
                target_temp_c=decision.get("target_temp_c"),
                dry_run=args.dry_run,
            )

    _print_json(
        {
            "status": unit,
            "decision": decision,
            "applied": applied,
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
    set_p.add_argument("--temp", type=float, help="Target temperature °C (10–30)")
    set_p.add_argument("--fan", choices=["min", "max", "auto"])
    set_p.add_argument("--swing", choices=["on", "off"])
    set_p.add_argument(
        "--dry-run",
        action="store_true",
        help="Show payload without sending a command",
    )

    decide = sub.add_parser(
        "decide",
        help="Fetch status and recommend heat / off / leave (optional apply)",
    )
    decide.add_argument("--unit-id", help="Unit id (or AIRPATROL_UNIT_ID)")
    decide.add_argument(
        "--price",
        type=float,
        default=None,
        help="Electricity price SEK/kWh (optional decision input)",
    )
    decide.add_argument(
        "--heat-below",
        type=float,
        default=18.0,
        help="Heat when room temp is below this °C (default 18)",
    )
    decide.add_argument(
        "--target-temp",
        type=float,
        default=20.0,
        help="Target °C when deciding to heat (default 20)",
    )
    decide.add_argument(
        "--min-on-minutes",
        type=int,
        default=45,
        help="Avoid turning off sooner than this after a change (default 45)",
    )
    decide.add_argument(
        "--min-off-minutes",
        type=int,
        default=30,
        help="Avoid turning on sooner than this after a change (default 30)",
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
