from pathlib import Path
from unittest.mock import patch

from airpatrol_remote.report import (
    PAGE_RECENT_ROWS,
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
    assert "sensor_c" in text.splitlines()[0]


def test_ensure_docs_creates_csv(tmp_path: Path):
    docs = ensure_docs(tmp_path / "docs")
    assert (docs / "index.html").exists()
    assert (docs / "history.csv").exists()
    html = (docs / "index.html").read_text(encoding="utf-8")
    assert "history.csv" in html
    assert "RECENT_LIMIT" in html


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

        # Local staging on agent branch
        if cmd[:3] == ["git", "diff", "--cached"] and cwd == repo:
            Result.stdout = "docs/history.csv\n"
            return Result()

        # Worktree add creates the directory so copytree can run
        if cmd[:3] == ["git", "worktree", "add"]:
            work = Path(cmd[cmd.index("--detach") + 1])
            work.mkdir(parents=True, exist_ok=True)
            return Result()

        # Staging inside worktree after copy
        if cmd[:3] == ["git", "diff", "--cached"] and cwd != repo:
            Result.stdout = "docs/history.csv\n"
            return Result()

        return Result()

    with patch("airpatrol_remote.report.subprocess.run", side_effect=fake_run):
        out = publish_docs(docs)

    assert out["published"] is True
    assert out["branch"] == "main"
    assert out["method"] == "worktree_sync"
    assert ["git", "fetch", "origin", "main"] in calls
    assert any(c[:3] == ["git", "worktree", "add"] for c in calls)
    assert ["git", "push", "origin", "HEAD:refs/heads/main"] in calls
