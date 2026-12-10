from pathlib import Path
from unittest.mock import patch

from airpatrol_remote.report import (
    PAGE_RECENT_ROWS,
    _merge_csv_rows,
    _merge_docs_onto_tip,
    ensure_docs,
    publish_docs,
    record_decision,
)


def test_record_decision_writes_csv_and_index(tmp_path: Path):
    docs = tmp_path / "docs"
    out = record_decision(
        status={
            "unit_id": "47176",
            "name": "Controller 0",
            "mode": "off",
            "room_temp_c": 11.0,
        },
        decision={
            "action": "leave",
            "reason": "test",
            "reasons": ["price=1.0 SEK/kWh band=high (relative to last 24h)"],
            "thermal": {
                "effective_c": 11.0,
                "sensor_c": 11.0,
                "source": "sensor_trusted_off",
            },
        },
        price={"sek_per_kwh": 2.0, "band": "high", "area": "SE3", "window_median": 1.5},
        applied=None,
        dry_run=True,
        docs_dir=docs,
        weather={
            "outdoor_c": -3.2,
            "weather": "snow_light",
            "weather_code": 71,
            "wind_ms": 4.1,
        },
    )
    assert out["format"] == "csv"
    assert out["entries"] == 1
    assert out["page_recent_rows"] == PAGE_RECENT_ROWS
    assert (docs / "history.csv").exists()
    assert (docs / "index.html").exists()
    assert not (docs / "history.json").exists()
    text = (docs / "history.csv").read_text(encoding="utf-8")
    assert "leave" in text
    assert "Controller 0" in text
    header = text.splitlines()[0]
    assert "sensor_c" in header
    assert "outdoor_c" in header
    assert "weather" in header
    assert "-3.2" in text
    assert "snow_light" in text
    html = (docs / "index.html").read_text(encoding="utf-8")
    assert "Outdoor °C" in html
    assert "Previous" in html
    assert "month-summary" in html
    assert "Est. saved SEK" in html


def test_ensure_docs_creates_csv(tmp_path: Path):
    docs = ensure_docs(tmp_path / "docs")
    assert (docs / "index.html").exists()
    assert (docs / "history.csv").exists()
    html = (docs / "index.html").read_text(encoding="utf-8")
    assert "history.csv" in html
    assert "selectedMonth" in html
    assert "Previous" in html


def test_publish_docs_syncs_via_worktree_onto_report_branch(tmp_path: Path, monkeypatch):
    repo = tmp_path / "repo"
    docs = repo / "docs"
    repo.mkdir()
    ensure_docs(docs)
    (docs / "history.csv").write_text(
        "ts_stockholm\n2026-12-09 16:03:55 CET\n", encoding="utf-8"
    )
    monkeypatch.chdir(repo)
    monkeypatch.setenv("AIRPATROL_REPORT_BRANCH", "main")

    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(list(cmd))
        cwd = Path(kwargs.get("cwd") or repo)

        class Result:
            returncode = 0
            stdout = ""
            stderr = ""

        # Worktree add creates the directory so copytree can run
        if cmd[:3] == ["git", "worktree", "add"]:
            work = Path(cmd[cmd.index("--detach") + 1])
            work.mkdir(parents=True, exist_ok=True)
            return Result()

        # Staging inside worktree after copy
        if cmd[:3] == ["git", "diff", "--cached"]:
            Result.stdout = "docs/history.csv\n"
            return Result()

        return Result()

    with patch("airpatrol_remote.report.subprocess.run", side_effect=fake_run):
        out = publish_docs(docs)

    assert out["published"] is True
    assert out["branch"] == "main"
    assert out["method"] == "worktree_merge"
    assert ["git", "fetch", "origin", "main"] in calls
    assert any(c[:3] == ["git", "worktree", "add"] for c in calls)
    assert ["git", "push", "origin", "HEAD:refs/heads/main"] in calls


def test_merge_csv_rows_keeps_tip_and_local_by_key():
    tip = [
        {
            "ts_utc": "2026-12-10T05:00:00+00:00",
            "ts_stockholm": "2026-12-10 06:00:00 CET",
            "action": "leave",
        },
        {
            "ts_utc": "2026-12-10T04:00:00+00:00",
            "ts_stockholm": "2026-12-10 05:00:00 CET",
            "action": "heat",
        },
    ]
    local = [
        {
            "ts_utc": "2026-12-10T05:30:00+00:00",
            "ts_stockholm": "2026-12-10 06:30:00 CET",
            "action": "off",
        },
        {
            # Same key as tip row — local wins
            "ts_utc": "2026-12-10T05:00:00+00:00",
            "ts_stockholm": "2026-12-10 06:00:00 CET",
            "action": "leave-local",
        },
    ]
    merged = _merge_csv_rows(tip, local, key_fields=("ts_utc", "ts_stockholm"))
    assert [r["ts_utc"] for r in merged] == [
        "2026-12-10T05:30:00+00:00",
        "2026-12-10T05:00:00+00:00",
        "2026-12-10T04:00:00+00:00",
    ]
    assert merged[1]["action"] == "leave-local"


def test_merge_docs_onto_tip_preserves_remote_history(tmp_path: Path):
    tip = tmp_path / "tip_docs"
    local = tmp_path / "local_docs"
    ensure_docs(tip)
    ensure_docs(local)

    header = (
        "ts_stockholm,ts_utc,unit_id,unit_name,mode,sensor_c,effective_c,"
        "estimated_c,thermal_source,hours_heating,price_sek_per_kwh,price_band,"
        "price_area,price_window_median,action,applied,dry_run,changes,reason\n"
    )
    tip_row = (
        "2026-12-10 06:37:17 CET,2026-12-10T05:37:17+00:00,47176,Controller 0,"
        "heat,24.5,24.5,24.5,estimated_while_heating,0.0,1.0,low,SE3,1.5,"
        "off,True,False,,tip-only\n"
    )
    local_old = (
        "2026-12-10 06:10:12 CET,2026-12-10T05:10:12+00:00,47176,Controller 0,"
        "off,13.1,13.1,13.1,sensor_trusted_off,0.0,1.0,low,SE3,1.5,"
        "heat,True,False,,shared\n"
    )
    local_new = (
        "2026-12-10 07:08:03 CET,2026-12-10T06:08:03+00:00,47176,Controller 0,"
        "off,14.8,14.8,14.8,sensor_trusted_off,0.0,1.0,low,SE3,1.5,"
        "leave,False,False,,local-new\n"
    )
    (tip / "history.csv").write_text(header + tip_row + local_old, encoding="utf-8")
    # Stale local checkout: missing tip_row, has its own new row
    (local / "history.csv").write_text(header + local_new + local_old, encoding="utf-8")

    info = _merge_docs_onto_tip(local_docs=local, tip_docs=tip)
    text = (tip / "history.csv").read_text(encoding="utf-8")
    assert "tip-only" in text
    assert "local-new" in text
    assert "shared" in text
    assert info["history_rows"] == 3
