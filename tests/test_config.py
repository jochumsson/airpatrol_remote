import json
from pathlib import Path

import pytest

from airpatrol_remote.config import load_config


def test_load_repo_config_has_hysteresis_and_facility(monkeypatch):
    monkeypatch.chdir(Path(__file__).resolve().parents[1])
    # Clear legacy overrides so the committed file is what we see.
    for env_name in (
        "AIRPATROL_FLOOR_C",
        "AIRPATROL_MAINTAIN_C",
        "AIRPATROL_REHEAT_C",
        "AIRPATROL_MIN_ON_MINUTES",
        "AIRPATROL_MIN_OFF_MINUTES",
        "AIRPATROL_FACILITY_NAME",
        "AIRPATROL_LAT",
        "AIRPATROL_LON",
        "AIRPATROL_CONFIG",
    ):
        monkeypatch.delenv(env_name, raising=False)

    cfg = load_config("airpatrol.config.json")
    assert cfg["floor_c"] == 9.0
    assert cfg["maintain_c"] == 14.0
    assert cfg["hysteresis_upper_c"] == 2.0
    assert cfg["hysteresis_lower_c"] == 0.0
    assert cfg["reheat_c"] == 12.0  # maintain − upper hysteresis
    assert cfg["min_on_minutes"] == 120
    assert cfg["min_off_minutes"] == 120
    assert "Raggarön" in cfg["facility_name"]
    assert cfg["latitude"] == 60.2
    assert cfg["report_branch"] == "main"


def test_reheat_derived_from_upper_hysteresis(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("AIRPATROL_REHEAT_C", raising=False)
    path = tmp_path / "cfg.json"
    path.write_text(
        json.dumps(
            {
                "maintain_c": 14,
                "hysteresis_upper_c": 2,
                "hysteresis_lower_c": 0,
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(path)
    assert cfg["reheat_c"] == 12.0
    assert cfg["hysteresis_lower_c"] == 0.0


def test_missing_file_uses_defaults(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("AIRPATROL_REHEAT_C", raising=False)
    monkeypatch.delenv("AIRPATROL_MAINTAIN_C", raising=False)
    cfg = load_config(tmp_path / "nope.json")
    assert cfg["maintain_c"] == 14.0
    assert cfg["reheat_c"] == 12.0  # maintain − 2


def test_file_values_and_env_override(tmp_path: Path, monkeypatch):
    path = tmp_path / "airpatrol.config.json"
    path.write_text(
        json.dumps({"floor_c": 8, "maintain_c": 15, "reheat_c": 11}),
        encoding="utf-8",
    )
    monkeypatch.delenv("AIRPATROL_FLOOR_C", raising=False)
    cfg = load_config(path)
    assert cfg["floor_c"] == 8.0
    assert cfg["maintain_c"] == 15.0
    assert cfg["reheat_c"] == 11.0

    monkeypatch.setenv("AIRPATROL_FLOOR_C", "7.5")
    cfg2 = load_config(path)
    assert cfg2["floor_c"] == 7.5


def test_blank_env_does_not_override(tmp_path: Path, monkeypatch):
    path = tmp_path / "cfg.json"
    path.write_text(json.dumps({"pump_kw": 1.2}), encoding="utf-8")
    monkeypatch.setenv("AIRPATROL_PUMP_KW", "  ")
    cfg = load_config(path)
    assert cfg["pump_kw"] == 1.2


def test_unknown_key_rejected(tmp_path: Path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"not_a_key": 1}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unknown config keys"):
        load_config(path)


def test_cli_defaults_come_from_config(tmp_path: Path, monkeypatch):
    path = tmp_path / "custom.json"
    path.write_text(
        json.dumps(
            {
                "floor_c": 8.5,
                "maintain_c": 13.0,
                "reheat_c": 10.5,
                "min_on_minutes": 90,
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.delenv("AIRPATROL_FLOOR_C", raising=False)
    monkeypatch.delenv("AIRPATROL_MAINTAIN_C", raising=False)
    monkeypatch.delenv("AIRPATROL_REHEAT_C", raising=False)
    monkeypatch.delenv("AIRPATROL_MIN_ON_MINUTES", raising=False)

    from airpatrol_remote.cli import build_parser

    cfg = load_config(path)
    parser = build_parser(cfg)
    args = parser.parse_args(
        ["--config", str(path), "decide", "--no-fetch-price", "--price-band", "high"]
    )
    assert args.floor == 8.5
    assert args.maintain == 13.0
    assert args.reheat == 10.5
    assert args.min_on_minutes == 90
