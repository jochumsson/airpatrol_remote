from pathlib import Path

from airpatrol_remote.report import PAGE_RECENT_ROWS, ensure_docs, record_decision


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
