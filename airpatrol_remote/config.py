"""Non-secret runtime settings from ``airpatrol.config.json``.

Secrets (email / password) stay in the environment. Everything else that used
to be a pile of ``AIRPATROL_*`` knobs lives in one JSON file so the active
policy is easy to scan and edit on ``main``.

Precedence for decide/status defaults:
1. Explicit CLI flags
2. Values in the config file
3. Built-in defaults below

Optional legacy env vars still override the file when set (blank secrets
style empty strings are treated as unset).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .decide import DEFAULT_HYSTERESIS_C, DEFAULT_MIN_OFF_MINUTES, DEFAULT_MIN_ON_MINUTES
from .savings import DEFAULT_PRICE_SURCHARGE_SEK, DEFAULT_PUMP_KW
from .thermal import DEFAULT_HEAT_RISE_C_PER_HOUR
from .weather import DEFAULT_FACILITY_NAME, DEFAULT_LAT, DEFAULT_LON

DEFAULT_CONFIG_PATH = Path("airpatrol.config.json")

# Built-in defaults — also the schema of keys we understand.
# Span is floor_c … maintain_c. Hysteresis deltas:
#   hysteresis_upper_c — degrees below maintain before a new low-price boost
#   hysteresis_lower_c — reserved (0 = no extra band above floor)
DEFAULTS: dict[str, Any] = {
    "unit_id": None,
    "price_area": "SE3",
    "price_low_percentile": 50.0,
    "price_high_percentile": 50.0,
    "floor_c": 9.0,
    "maintain_c": 14.0,
    "hysteresis_upper_c": DEFAULT_HYSTERESIS_C,
    "hysteresis_lower_c": 0.0,
    "reheat_c": None,  # optional override; else maintain − hysteresis_upper_c
    "boost_temp_c": 20.0,
    "heat_rise_c_per_hour": DEFAULT_HEAT_RISE_C_PER_HOUR,
    "min_on_minutes": DEFAULT_MIN_ON_MINUTES,
    "min_off_minutes": DEFAULT_MIN_OFF_MINUTES,
    "pump_kw": DEFAULT_PUMP_KW,
    "price_surcharge_sek": DEFAULT_PRICE_SURCHARGE_SEK,
    "facility_name": DEFAULT_FACILITY_NAME,
    "latitude": DEFAULT_LAT,
    "longitude": DEFAULT_LON,
    "state_path": "docs/controller_state.json",
    "docs_dir": "docs",
    "report_branch": "main",
}

# Env names that still override matching config keys when non-blank.
_ENV_OVERRIDES: dict[str, str] = {
    "unit_id": "AIRPATROL_UNIT_ID",
    "price_area": "AIRPATROL_PRICE_AREA",
    "floor_c": "AIRPATROL_FLOOR_C",
    "maintain_c": "AIRPATROL_MAINTAIN_C",
    "reheat_c": "AIRPATROL_REHEAT_C",
    "min_on_minutes": "AIRPATROL_MIN_ON_MINUTES",
    "min_off_minutes": "AIRPATROL_MIN_OFF_MINUTES",
    "pump_kw": "AIRPATROL_PUMP_KW",
    "price_surcharge_sek": "AIRPATROL_PRICE_SURCHARGE_SEK",
    "facility_name": "AIRPATROL_FACILITY_NAME",
    "latitude": "AIRPATROL_LAT",
    "longitude": "AIRPATROL_LON",
    "state_path": "AIRPATROL_STATE_PATH",
    "docs_dir": "AIRPATROL_DOCS_DIR",
    "report_branch": "AIRPATROL_REPORT_BRANCH",
}

_FLOAT_KEYS = {
    "price_low_percentile",
    "price_high_percentile",
    "floor_c",
    "maintain_c",
    "hysteresis_upper_c",
    "hysteresis_lower_c",
    "reheat_c",
    "boost_temp_c",
    "heat_rise_c_per_hour",
    "pump_kw",
    "price_surcharge_sek",
    "latitude",
    "longitude",
}
_INT_KEYS = {"min_on_minutes", "min_off_minutes"}


def default_config_path() -> Path:
    raw = os.environ.get("AIRPATROL_CONFIG")
    if raw and raw.strip():
        return Path(raw.strip())
    return DEFAULT_CONFIG_PATH


def load_config(path: Path | str | None = None) -> dict[str, Any]:
    """Load config JSON, merge defaults, then apply non-blank env overrides."""
    cfg_path = Path(path) if path is not None else default_config_path()
    data: dict[str, Any] = {}
    if cfg_path.is_file():
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Config root must be a JSON object: {cfg_path}")
        unknown = sorted(set(raw) - set(DEFAULTS))
        if unknown:
            raise ValueError(
                f"Unknown config keys in {cfg_path}: {', '.join(unknown)}"
            )
        data = raw

    out: dict[str, Any] = {**DEFAULTS}
    for key, value in data.items():
        out[key] = value

    for key, env_name in _ENV_OVERRIDES.items():
        env_val = _env_nonblank(env_name)
        if env_val is not None:
            out[key] = env_val

    return _normalize(out)


def _env_nonblank(name: str) -> str | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    text = raw.strip()
    return text if text else None


def _normalize(cfg: dict[str, Any]) -> dict[str, Any]:
    out = dict(cfg)

    for key in _FLOAT_KEYS:
        if out.get(key) is None:
            continue
        out[key] = float(out[key])
    for key in _INT_KEYS:
        if out.get(key) is None:
            continue
        out[key] = int(out[key])

    unit = out.get("unit_id")
    if unit is not None:
        text = str(unit).strip()
        out["unit_id"] = text or None

    if out.get("hysteresis_upper_c") is None:
        out["hysteresis_upper_c"] = float(DEFAULT_HYSTERESIS_C)
    if out.get("hysteresis_lower_c") is None:
        out["hysteresis_lower_c"] = 0.0

    # Reheat trip = maintain − upper hysteresis (lower hysteresis stays 0 for now).
    if out.get("reheat_c") is None:
        out["reheat_c"] = float(out["maintain_c"]) - float(out["hysteresis_upper_c"])

    for path_key in ("state_path", "docs_dir", "report_branch", "price_area"):
        if out.get(path_key) is not None:
            out[path_key] = str(out[path_key]).strip()

    if out.get("facility_name") is not None:
        out["facility_name"] = str(out["facility_name"]).strip()

    return out
