"""Persist last trusted temperature / heat-run timing between hourly runs."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_STATE_PATH = Path(
    os.environ.get("AIRPATROL_STATE_PATH", "docs/controller_state.json")
)


def load_state(path: Path | None = None) -> dict[str, Any]:
    state_path = path or DEFAULT_STATE_PATH
    if not state_path.exists():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def save_state(state: dict[str, Any], path: Path | None = None) -> Path:
    state_path = path or DEFAULT_STATE_PATH
    payload = dict(state)
    payload["updated_at"] = _now_iso()
    state_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return state_path


def minutes_since(iso_ts: str | None, *, now: datetime | None = None) -> int | None:
    if not iso_ts:
        return None
    try:
        then = datetime.fromisoformat(iso_ts)
    except ValueError:
        return None
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    return max(0, int((current - then).total_seconds() // 60))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
