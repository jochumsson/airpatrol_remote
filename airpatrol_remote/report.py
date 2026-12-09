"""Decision history for GitHub Pages reporting."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

STOCKHOLM = ZoneInfo("Europe/Stockholm")
DEFAULT_DOCS_DIR = Path("docs")
MAX_HISTORY = 2000

INDEX_HTML = """<!DOCTYPE html>
<html lang="sv">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AirPatrol — decision log</title>
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,500;9..144,700&family=IBM+Plex+Sans:wght@400;500;600&display=swap" rel="stylesheet" />
  <style>
    :root {
      --bg0: #e7eef2;
      --bg1: #f7fafb;
      --ink: #152028;
      --muted: #5b6b76;
      --line: #c5d0d8;
      --heat: #b5451b;
      --off: #2f5d50;
      --leave: #6a7c89;
      --high: #8a3b2b;
      --low: #2f6b4f;
      --card: rgba(255,255,255,0.72);
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      color: var(--ink);
      font-family: "IBM Plex Sans", sans-serif;
      background:
        radial-gradient(1200px 500px at 10% -10%, #d8e8f0 0%, transparent 55%),
        radial-gradient(900px 400px at 100% 0%, #f0e2d4 0%, transparent 50%),
        linear-gradient(180deg, var(--bg0), var(--bg1));
    }
    main {
      width: min(1100px, calc(100% - 2rem));
      margin: 0 auto;
      padding: 2.5rem 0 4rem;
    }
    h1 {
      font-family: Fraunces, Georgia, serif;
      font-weight: 700;
      font-size: clamp(2rem, 4vw, 3rem);
      letter-spacing: -0.02em;
      margin: 0 0 0.35rem;
    }
    .lede {
      color: var(--muted);
      max-width: 42rem;
      line-height: 1.5;
      margin: 0 0 1.75rem;
    }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 1.25rem;
      margin-bottom: 1.5rem;
      color: var(--muted);
      font-size: 0.95rem;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 0.4rem;
      padding: 0.35rem 0.7rem;
      border: 1px solid var(--line);
      background: var(--card);
      backdrop-filter: blur(6px);
    }
    .pill strong { color: var(--ink); font-weight: 600; }
    .panel {
      border: 1px solid var(--line);
      background: var(--card);
      backdrop-filter: blur(8px);
      overflow: auto;
    }
    table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.92rem;
    }
    th, td {
      text-align: left;
      padding: 0.75rem 0.85rem;
      border-bottom: 1px solid var(--line);
      white-space: nowrap;
    }
    th {
      font-weight: 600;
      color: var(--muted);
      background: rgba(255,255,255,0.55);
      position: sticky;
      top: 0;
    }
    tr:hover td { background: rgba(21,32,40,0.03); }
    .action {
      font-weight: 600;
      text-transform: uppercase;
      letter-spacing: 0.04em;
      font-size: 0.78rem;
    }
    .action-heat { color: var(--heat); }
    .action-off { color: var(--off); }
    .action-leave { color: var(--leave); }
    .band-high { color: var(--high); font-weight: 600; }
    .band-low { color: var(--low); font-weight: 600; }
    .reason {
      white-space: normal;
      min-width: 16rem;
      max-width: 28rem;
      color: var(--muted);
    }
    .empty {
      padding: 2rem;
      color: var(--muted);
    }
    footer {
      margin-top: 1.25rem;
      color: var(--muted);
      font-size: 0.85rem;
    }
    a { color: var(--ink); }
  </style>
</head>
<body>
  <main>
    <h1>AirPatrol decision log</h1>
    <p class="lede">
      Hourly frost/economy controller readings: sensor vs effective temperature,
      electricity price band vs the last 24 hours, and the action taken.
    </p>
    <div class="meta" id="meta">Loading…</div>
    <div class="panel" id="table-wrap"><div class="empty">Loading history…</div></div>
    <footer>
      Data: <code>history.json</code> · Times in Europe/Stockholm ·
      Spot prices via elprisetjustnu.se
    </footer>
  </main>
  <script>
    function fmtNum(v, digits=1) {
      if (v === null || v === undefined || Number.isNaN(v)) return "—";
      return Number(v).toFixed(digits);
    }
    function actionClass(a) {
      if (a === "heat") return "action action-heat";
      if (a === "off") return "action action-off";
      return "action action-leave";
    }
    function bandClass(b) {
      if (b === "high") return "band-high";
      if (b === "low") return "band-low";
      return "";
    }
    async function load() {
      let entries = [];
      try {
        const res = await fetch("history.json", { cache: "no-store" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        const data = await res.json();
        entries = Array.isArray(data.entries) ? data.entries : [];
        const updated = data.updated_at_stockholm || data.updated_at || "—";
        document.getElementById("meta").innerHTML = `
          <span class="pill">Entries <strong>${entries.length}</strong></span>
          <span class="pill">Updated <strong>${updated}</strong></span>
          <span class="pill">Latest action <strong>${entries[0] ? entries[0].action : "—"}</strong></span>
        `;
      } catch (err) {
        document.getElementById("meta").textContent = "Could not load history.json";
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">Failed to load history: ${err}</div>`;
        return;
      }
      if (!entries.length) {
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">No decisions recorded yet.</div>`;
        return;
      }
      const rows = entries.map(e => `
        <tr>
          <td>${e.ts_stockholm || e.ts_utc || "—"}</td>
          <td class="${actionClass(e.action)}">${e.action || "—"}</td>
          <td>${fmtNum(e.sensor_c)}</td>
          <td>${fmtNum(e.effective_c)}</td>
          <td>${e.thermal_source || "—"}</td>
          <td>${fmtNum(e.price_sek_per_kwh, 3)}</td>
          <td class="${bandClass(e.price_band)}">${e.price_band || "—"}</td>
          <td>${e.applied ? "yes" : (e.dry_run ? "dry-run" : "no")}</td>
          <td class="reason">${e.reason || "—"}</td>
        </tr>
      `).join("");
      document.getElementById("table-wrap").innerHTML = `
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Action</th>
              <th>Sensor °C</th>
              <th>Effective °C</th>
              <th>Temp source</th>
              <th>Spot SEK</th>
              <th>Band</th>
              <th>Applied</th>
              <th>Reason</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      `;
    }
    load();
  </script>
</body>
</html>
"""


def ensure_docs(docs_dir: Path | None = None) -> Path:
    root = docs_dir or DEFAULT_DOCS_DIR
    root.mkdir(parents=True, exist_ok=True)
    index = root / "index.html"
    if not index.exists() or "AirPatrol decision log" not in index.read_text(
        encoding="utf-8"
    ):
        index.write_text(INDEX_HTML, encoding="utf-8")
    history = root / "history.json"
    if not history.exists():
        _write_history(history, [])
    return root


def record_decision(
    *,
    status: dict[str, Any],
    decision: dict[str, Any],
    price: dict[str, Any] | None,
    applied: dict[str, Any] | None,
    dry_run: bool,
    docs_dir: Path | None = None,
) -> dict[str, Any]:
    """Append one decision snapshot and refresh docs/history.json + index.html."""
    root = ensure_docs(docs_dir)
    history_path = root / "history.json"
    entries = _read_history(history_path)
    now = datetime.now(timezone.utc)
    thermal = decision.get("thermal") or {}
    entry = {
        "ts_utc": now.isoformat(),
        "ts_stockholm": now.astimezone(STOCKHOLM).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "unit_id": status.get("unit_id"),
        "unit_name": status.get("name"),
        "mode": status.get("mode"),
        "sensor_c": status.get("room_temp_c"),
        "effective_c": thermal.get("effective_c"),
        "estimated_c": thermal.get("estimated_c"),
        "thermal_source": thermal.get("source"),
        "hours_heating": thermal.get("hours_heating"),
        "price_sek_per_kwh": (price or {}).get("sek_per_kwh"),
        "price_band": (price or {}).get("band")
        or _band_from_reasons(decision.get("reasons")),
        "price_area": (price or {}).get("area"),
        "price_window_median": (price or {}).get("window_median"),
        "action": decision.get("action"),
        "reason": decision.get("reason"),
        "reasons": decision.get("reasons"),
        "applied": bool(applied) and not dry_run and not (applied or {}).get("dry_run"),
        "dry_run": bool(dry_run or (applied or {}).get("dry_run")),
        "changes": (applied or {}).get("changes"),
    }
    entries.insert(0, entry)
    entries = entries[:MAX_HISTORY]
    _write_history(history_path, entries)
    (root / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    return {
        "docs_dir": str(root),
        "history_path": str(history_path),
        "entries": len(entries),
        "latest": entry,
    }


def publish_docs(
    docs_dir: Path | None = None,
    *,
    message: str | None = None,
) -> dict[str, Any]:
    """Commit and push docs/ so GitHub Pages can serve the report."""
    root = ensure_docs(docs_dir)
    repo = Path.cwd()
    rel = os.path.relpath(root, repo)
    subprocess.run(["git", "add", "--", rel], check=True, cwd=repo)
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--", rel],
        check=True,
        cwd=repo,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if not staged:
        return {"published": False, "reason": "no_docs_changes"}

    msg = message or (
        "Update AirPatrol decision report "
        f"{datetime.now(STOCKHOLM).strftime('%Y-%m-%d %H:%M %Z')}"
    )
    subprocess.run(["git", "commit", "-m", msg], check=True, cwd=repo)
    push = subprocess.run(
        ["git", "push"],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if push.returncode != 0:
        return {
            "published": False,
            "reason": "push_failed",
            "stderr": push.stderr[-500:],
        }
    return {"published": True, "files": staged.splitlines(), "message": msg}


def _band_from_reasons(reasons: Any) -> str | None:
    if not isinstance(reasons, list):
        return None
    for item in reasons:
        text = str(item)
        if "band=high" in text or text.endswith("band=high"):
            return "high"
        if "band=low" in text:
            return "low"
        if "band=mid" in text:
            return "mid"
        if "band=unknown" in text:
            return "unknown"
    return None


def _read_history(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if isinstance(data, dict) and isinstance(data.get("entries"), list):
        return list(data["entries"])
    if isinstance(data, list):
        return list(data)
    return []


def _write_history(path: Path, entries: list[dict[str, Any]]) -> None:
    now = datetime.now(timezone.utc)
    payload = {
        "updated_at": now.isoformat(),
        "updated_at_stockholm": now.astimezone(STOCKHOLM).strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        ),
        "entries": entries,
    }
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
