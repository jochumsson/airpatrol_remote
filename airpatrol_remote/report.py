"""Decision history CSV + GitHub Pages HTML (recent rows only)."""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .savings import SAVINGS_FIELDS

STOCKHOLM = ZoneInfo("Europe/Stockholm")
DEFAULT_DOCS_DIR = Path("docs")
MAX_CSV_ROWS = 20000
PAGE_RECENT_ROWS = 48  # ~2 days at hourly cadence
PAGE_SAVINGS_ROWS = 14

CSV_FIELDS = [
    "ts_stockholm",
    "ts_utc",
    "unit_id",
    "unit_name",
    "mode",
    "sensor_c",
    "effective_c",
    "estimated_c",
    "thermal_source",
    "hours_heating",
    "outdoor_c",
    "weather",
    "weather_code",
    "wind_ms",
    "price_sek_per_kwh",
    "price_band",
    "price_area",
    "price_window_median",
    "action",
    "applied",
    "dry_run",
    "changes",
    "reason",
]

INDEX_HTML = """<!DOCTYPE html>
<html lang="sv">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AirPatrol — recent decisions</title>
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
    .empty { padding: 2rem; color: var(--muted); }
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
    <h1>AirPatrol recent decisions</h1>
    <p class="lede">
      Latest controller runs only. Full decision history:
      <a href="history.csv"><code>history.csv</code></a>.
      Daily savings vs always-on boost:
      <a href="savings.csv"><code>savings.csv</code></a> (Excel-friendly).
    </p>
    <div class="meta" id="savings-meta">Loading savings…</div>
    <div class="panel" id="savings-wrap" style="margin-bottom:1.5rem"><div class="empty">Loading savings…</div></div>
    <div class="meta" id="meta">Loading…</div>
    <div class="panel" id="table-wrap"><div class="empty">Loading recent rows…</div></div>
    <footer>
      Showing up to __PAGE_RECENT_ROWS__ newest decision rows and
      __PAGE_SAVINGS_ROWS__ daily savings rows · Full data in CSV files ·
      Europe/Stockholm
    </footer>
  </main>
  <script>
    const RECENT_LIMIT = __PAGE_RECENT_ROWS__;
    const SAVINGS_LIMIT = __PAGE_SAVINGS_ROWS__;
    function fmtNum(v, digits=1) {
      if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return "—";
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
    function parseCsv(text) {
      const rows = [];
      let row = [], cell = "", i = 0, inQuotes = false;
      while (i < text.length) {
        const c = text[i];
        if (inQuotes) {
          if (c === '"') {
            if (text[i + 1] === '"') { cell += '"'; i += 2; continue; }
            inQuotes = false; i++; continue;
          }
          cell += c; i++; continue;
        }
        if (c === '"') { inQuotes = true; i++; continue; }
        if (c === ',') { row.push(cell); cell = ""; i++; continue; }
        if (c === '\\n') {
          row.push(cell); rows.push(row); row = []; cell = ""; i++; continue;
        }
        if (c === '\\r') { i++; continue; }
        cell += c; i++;
      }
      if (cell.length || row.length) { row.push(cell); rows.push(row); }
      if (!rows.length) return [];
      const headers = rows[0];
      return rows.slice(1).filter(r => r.some(v => v !== "")).map(r => {
        const obj = {};
        headers.forEach((h, idx) => { obj[h] = r[idx] ?? ""; });
        return obj;
      });
    }
    async function loadSavings() {
      try {
        const res = await fetch("savings.csv", { cache: "no-store" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        const all = parseCsv(await res.text());
        const recent = all.slice(0, SAVINGS_LIMIT);
        const latest = recent[0];
        document.getElementById("savings-meta").innerHTML = latest ? `
          <span class="pill">Last day <strong>${latest.day}</strong></span>
          <span class="pill">Saved <strong>${fmtNum(latest.saved_pct, 1)}%</strong></span>
          <span class="pill">Saved SEK <strong>${fmtNum(latest.saved_sek, 2)}</strong></span>
          <span class="pill">On <strong>${fmtNum(latest.hours_on, 1)} h</strong> / ${fmtNum(latest.hours_total, 1)} h</span>
          <span class="pill"><a href="savings.csv">Download savings CSV</a></span>
        ` : `
          <span class="pill">No daily savings yet</span>
          <span class="pill"><a href="savings.csv">savings.csv</a></span>
        `;
        if (!recent.length) {
          document.getElementById("savings-wrap").innerHTML =
            `<div class="empty">Daily savings appear after the midnight run.</div>`;
          return;
        }
        const rows = recent.map(e => `
          <tr>
            <td>${e.day || "—"}</td>
            <td>${fmtNum(e.saved_pct, 1)}%</td>
            <td>${fmtNum(e.saved_sek, 2)}</td>
            <td>${fmtNum(e.baseline_sek, 2)}</td>
            <td>${fmtNum(e.actual_sek, 2)}</td>
            <td>${fmtNum(e.hours_on, 2)}</td>
            <td>${fmtNum(e.hours_off, 2)}</td>
            <td>${fmtNum(e.pump_kw, 2)}</td>
            <td>${fmtNum(e.price_surcharge_sek, 2)}</td>
          </tr>
        `).join("");
        document.getElementById("savings-wrap").innerHTML = `
          <table>
            <thead>
              <tr>
                <th>Day</th>
                <th>Saved %</th>
                <th>Saved SEK</th>
                <th>Always-on SEK</th>
                <th>Actual SEK</th>
                <th>Hours on</th>
                <th>Hours off</th>
                <th>Assumed kW</th>
                <th>Surcharge SEK/kWh</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        `;
      } catch (err) {
        document.getElementById("savings-meta").textContent = "Could not load savings.csv";
        document.getElementById("savings-wrap").innerHTML =
          `<div class="empty">Failed to load savings.csv: ${err}</div>`;
      }
    }
    async function load() {
      await loadSavings();
      let entries = [];
      try {
        const res = await fetch("history.csv", { cache: "no-store" });
        if (!res.ok) throw new Error("HTTP " + res.status);
        entries = parseCsv(await res.text());
      } catch (err) {
        document.getElementById("meta").textContent = "Could not load history.csv";
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">Failed to load history.csv: ${err}</div>`;
        return;
      }
      // CSV is newest-first.
      const recent = entries.slice(0, RECENT_LIMIT);
      document.getElementById("meta").innerHTML = `
        <span class="pill">Shown <strong>${recent.length}</strong> / ${entries.length} total</span>
        <span class="pill">Latest <strong>${recent[0] ? recent[0].ts_stockholm : "—"}</strong></span>
        <span class="pill">Action <strong>${recent[0] ? recent[0].action : "—"}</strong></span>
        <span class="pill"><a href="history.csv">Download decisions CSV</a></span>
      `;
      if (!recent.length) {
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">No decisions recorded yet.</div>`;
        return;
      }
      const rows = recent.map(e => `
        <tr>
          <td>${e.ts_stockholm || e.ts_utc || "—"}</td>
          <td class="${actionClass(e.action)}">${e.action || "—"}</td>
          <td>${fmtNum(e.sensor_c)}</td>
          <td>${fmtNum(e.effective_c)}</td>
          <td>${fmtNum(e.outdoor_c)}</td>
          <td>${e.weather || "—"}</td>
          <td>${fmtNum(e.wind_ms, 1)}</td>
          <td>${e.thermal_source || "—"}</td>
          <td>${fmtNum(e.price_sek_per_kwh, 3)}</td>
          <td class="${bandClass(e.price_band)}">${e.price_band || "—"}</td>
          <td>${e.applied === "true" || e.applied === "True" ? "yes" : (e.dry_run === "true" || e.dry_run === "True" ? "dry-run" : "no")}</td>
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
              <th>Outdoor °C</th>
              <th>Weather</th>
              <th>Wind m/s</th>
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
""".replace("__PAGE_RECENT_ROWS__", str(PAGE_RECENT_ROWS)).replace(
    "__PAGE_SAVINGS_ROWS__", str(PAGE_SAVINGS_ROWS)
)


def ensure_docs(docs_dir: Path | None = None) -> Path:
    root = docs_dir or DEFAULT_DOCS_DIR
    root.mkdir(parents=True, exist_ok=True)
    index = root / "index.html"
    index.write_text(INDEX_HTML, encoding="utf-8")
    csv_path = root / "history.csv"
    if not csv_path.exists():
        with csv_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
            writer.writeheader()
    savings_path = root / "savings.csv"
    if not savings_path.exists():
        with savings_path.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=SAVINGS_FIELDS)
            writer.writeheader()
    # Drop legacy JSON log if present — CSV is the source of truth for tools.
    legacy = root / "history.json"
    if legacy.exists():
        legacy.unlink()
    return root


def record_decision(
    *,
    status: dict[str, Any],
    decision: dict[str, Any],
    price: dict[str, Any] | None,
    applied: dict[str, Any] | None,
    dry_run: bool,
    docs_dir: Path | None = None,
    weather: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Append one decision row to docs/history.csv and refresh the HTML shell."""
    root = ensure_docs(docs_dir)
    csv_path = root / "history.csv"
    now = datetime.now(timezone.utc)
    thermal = decision.get("thermal") or {}
    changes = (applied or {}).get("changes")
    wx = weather or {}
    entry = {
        "ts_stockholm": now.astimezone(STOCKHOLM).strftime("%Y-%m-%d %H:%M:%S %Z"),
        "ts_utc": now.isoformat(),
        "unit_id": status.get("unit_id"),
        "unit_name": status.get("name"),
        "mode": status.get("mode"),
        "sensor_c": status.get("room_temp_c"),
        "effective_c": thermal.get("effective_c"),
        "estimated_c": thermal.get("estimated_c"),
        "thermal_source": thermal.get("source"),
        "hours_heating": thermal.get("hours_heating"),
        "outdoor_c": wx.get("outdoor_c"),
        "weather": wx.get("weather") or "",
        "weather_code": wx.get("weather_code"),
        "wind_ms": wx.get("wind_ms"),
        "price_sek_per_kwh": (price or {}).get("sek_per_kwh"),
        "price_band": (price or {}).get("band")
        or _band_from_reasons(decision.get("reasons")),
        "price_area": (price or {}).get("area"),
        "price_window_median": (price or {}).get("window_median"),
        "action": decision.get("action"),
        "applied": bool(applied) and not dry_run and not (applied or {}).get("dry_run"),
        "dry_run": bool(dry_run or (applied or {}).get("dry_run")),
        "changes": _changes_cell(changes),
        "reason": decision.get("reason"),
    }

    existing = _read_csv(csv_path)
    existing.insert(0, {k: entry.get(k) for k in CSV_FIELDS})
    existing = existing[:MAX_CSV_ROWS]
    _write_csv(csv_path, existing)
    (root / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    return {
        "docs_dir": str(root),
        "history_path": str(csv_path),
        "format": "csv",
        "entries": len(existing),
        "page_recent_rows": PAGE_RECENT_ROWS,
        "latest": entry,
    }


def publish_docs(
    docs_dir: Path | None = None,
    *,
    message: str | None = None,
    report_branch: str | None = None,
) -> dict[str, Any]:
    """Merge local docs/ onto the Pages branch tip (default: main) and push.

    Cursor Automations run on ephemeral ``cursor/bc-...`` branches that often
    diverge from ``main``. Pushing ``HEAD:main`` then fails as non-fast-forward,
    and a plain ``git push`` only updates the throwaway branch.

    Concurrent agents also race: each checks out a stale ``docs/history.csv``,
    appends one row, then used to *replace* tip ``docs/`` entirely — wiping the
    other agent's rows. This now starts from ``origin/<report-branch>``, merges
    CSV history/savings by key, and only overlays other local docs files.
    """
    root = ensure_docs(docs_dir)
    repo = Path.cwd()
    rel = os.path.relpath(root, repo)
    raw_branch = report_branch or os.environ.get("AIRPATROL_REPORT_BRANCH") or "main"
    branch = raw_branch.strip() or "main"

    msg = message or (
        "Update AirPatrol decision report "
        f"{datetime.now(STOCKHOLM).strftime('%Y-%m-%d %H:%M %Z')}"
    )

    # Only commit on the Pages branch (main). Do not create commits on Cursor's
    # ephemeral working branch — that caused divergent histories and confusion.
    fetch = subprocess.run(
        ["git", "fetch", "origin", branch],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if fetch.returncode != 0:
        return {
            "published": False,
            "reason": "fetch_failed",
            "branch": branch,
            "stderr": (fetch.stderr or fetch.stdout)[-500:],
        }

    work = repo / ".airpatrol_publish_wt"
    _cleanup_publish_worktree(repo, work)

    add = subprocess.run(
        ["git", "worktree", "add", "--detach", str(work), f"origin/{branch}"],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if add.returncode != 0:
        return {
            "published": False,
            "reason": "worktree_failed",
            "branch": branch,
            "stderr": (add.stderr or add.stdout)[-500:],
        }

    try:
        dest = work / rel
        dest.mkdir(parents=True, exist_ok=True)
        merge_info = _merge_docs_onto_tip(local_docs=root, tip_docs=dest)

        subprocess.run(["git", "add", "--", rel], check=True, cwd=work)
        wt_staged = subprocess.run(
            ["git", "diff", "--cached", "--name-only", "--", rel],
            check=True,
            cwd=work,
            capture_output=True,
            text=True,
        ).stdout.strip()
        if not wt_staged:
            return {
                "published": False,
                "reason": "no_docs_changes",
                "branch": branch,
                "merge": merge_info,
            }

        subprocess.run(["git", "commit", "-m", msg], check=True, cwd=work)
        push = subprocess.run(
            ["git", "push", "origin", f"HEAD:refs/heads/{branch}"],
            cwd=work,
            capture_output=True,
            text=True,
        )
        if push.returncode != 0:
            return {
                "published": False,
                "reason": "push_failed",
                "branch": branch,
                "stderr": (push.stderr or push.stdout)[-500:],
                "merge": merge_info,
            }
        return {
            "published": True,
            "files": wt_staged.splitlines(),
            "message": msg,
            "branch": branch,
            "method": "worktree_merge",
            "merge": merge_info,
        }
    finally:
        _cleanup_publish_worktree(repo, work)


def _merge_docs_onto_tip(*, local_docs: Path, tip_docs: Path) -> dict[str, Any]:
    """Merge local decision CSVs into tip docs/; overlay other local files."""
    tip_docs.mkdir(parents=True, exist_ok=True)

    hist_path = "history.csv"
    tip_hist = _read_csv(tip_docs / hist_path)
    local_hist = _read_csv(local_docs / hist_path)
    merged_hist = _merge_csv_rows(
        tip_hist, local_hist, key_fields=("ts_utc", "ts_stockholm")
    )
    _write_csv(tip_docs / hist_path, merged_hist)

    sav_path = "savings.csv"
    tip_sav = _read_csv_fields(tip_docs / sav_path, SAVINGS_FIELDS)
    local_sav = _read_csv_fields(local_docs / sav_path, SAVINGS_FIELDS)
    merged_sav = _merge_csv_rows(tip_sav, local_sav, key_fields=("day",))
    _write_csv_fields(tip_docs / sav_path, merged_sav, SAVINGS_FIELDS)

    # HTML shell + any other local artifacts (e.g. controller_state.json).
    overlaid: list[str] = []
    for path in local_docs.iterdir():
        if not path.is_file():
            continue
        if path.name in {hist_path, sav_path}:
            continue
        dest = tip_docs / path.name
        if path.name == "controller_state.json" and dest.exists():
            if not _state_is_newer(path, dest):
                continue
        shutil.copy2(path, dest)
        overlaid.append(path.name)

    return {
        "history_rows": len(merged_hist),
        "history_tip": len(tip_hist),
        "history_local": len(local_hist),
        "savings_rows": len(merged_sav),
        "overlaid": overlaid,
    }


def _merge_csv_rows(
    tip_rows: list[dict[str, Any]],
    local_rows: list[dict[str, Any]],
    *,
    key_fields: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Union tip + local rows; local wins on the same key; newest-first."""
    by_key: dict[str, dict[str, Any]] = {}
    order_keys: list[str] = []

    def _key(row: dict[str, Any]) -> str | None:
        for field in key_fields:
            val = row.get(field)
            if val is not None and str(val).strip() != "":
                return str(val)
        return None

    for row in tip_rows + local_rows:
        key = _key(row)
        if key is None:
            continue
        if key not in by_key:
            order_keys.append(key)
        by_key[key] = row

    merged = [by_key[k] for k in order_keys]

    def _sort_key(row: dict[str, Any]) -> str:
        return str(row.get("ts_utc") or row.get("day") or row.get("ts_stockholm") or "")

    merged.sort(key=_sort_key, reverse=True)
    return merged[:MAX_CSV_ROWS]


def _state_is_newer(local: Path, tip: Path) -> bool:
    """Prefer controller_state.json with the later updated_at (or local if unclear)."""
    try:
        local_data = json.loads(local.read_text(encoding="utf-8"))
        tip_data = json.loads(tip.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True
    local_ts = str(local_data.get("updated_at") or "")
    tip_ts = str(tip_data.get("updated_at") or "")
    if not local_ts:
        return False
    if not tip_ts:
        return True
    return local_ts >= tip_ts


def _cleanup_publish_worktree(repo: Path, work: Path) -> None:
    if work.exists():
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(work)],
            cwd=repo,
            capture_output=True,
            text=True,
        )
        shutil.rmtree(work, ignore_errors=True)


def _changes_cell(changes: Any) -> str:
    if not changes:
        return ""
    if isinstance(changes, dict):
        return ";".join(f"{k}={v}" for k, v in sorted(changes.items()))
    return str(changes)


def _band_from_reasons(reasons: Any) -> str | None:
    if not isinstance(reasons, list):
        return None
    for item in reasons:
        text = str(item)
        if "band=high" in text:
            return "high"
        if "band=low" in text:
            return "low"
        if "band=mid" in text:
            return "mid"
        if "band=unknown" in text:
            return "unknown"
    return None


def _read_csv(path: Path) -> list[dict[str, Any]]:
    return _read_csv_fields(path, CSV_FIELDS)


def _read_csv_fields(path: Path, fields: list[str]) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        rows: list[dict[str, Any]] = []
        for row in reader:
            rows.append({k: row.get(k, "") for k in fields})
        return rows


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    _write_csv_fields(path, rows, CSV_FIELDS)


def _write_csv_fields(
    path: Path, rows: list[dict[str, Any]], fields: list[str]
) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fields})
