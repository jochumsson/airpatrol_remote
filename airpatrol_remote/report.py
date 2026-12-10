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
PAGE_RECENT_ROWS = 48  # legacy viewer hint; page now filters by calendar month
PAGE_SAVINGS_ROWS = 31  # up to one month of daily savings rows in the month view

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
  <title>AirPatrol — monthly decisions</title>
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
    h2 {
      font-family: Fraunces, Georgia, serif;
      font-weight: 600;
      font-size: 1.25rem;
      margin: 1.75rem 0 0.75rem;
    }
    .lede {
      color: var(--muted);
      max-width: 42rem;
      line-height: 1.5;
      margin: 0 0 1.5rem;
    }
    .month-nav {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.75rem;
      margin-bottom: 1.25rem;
    }
    .month-nav button {
      font: inherit;
      cursor: pointer;
      border: 1px solid var(--line);
      background: var(--card);
      color: var(--ink);
      padding: 0.45rem 0.85rem;
    }
    .month-nav button:disabled {
      opacity: 0.4;
      cursor: not-allowed;
    }
    .month-label {
      font-family: Fraunces, Georgia, serif;
      font-size: 1.35rem;
      font-weight: 600;
      min-width: 12rem;
      text-align: center;
    }
    .summary {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(9.5rem, 1fr));
      gap: 0.75rem;
      margin-bottom: 1.5rem;
    }
    .summary .stat {
      border: 1px solid var(--line);
      background: var(--card);
      backdrop-filter: blur(6px);
      padding: 0.9rem 1rem;
    }
    .summary .stat .label {
      color: var(--muted);
      font-size: 0.82rem;
      margin-bottom: 0.25rem;
    }
    .summary .stat .value {
      font-family: Fraunces, Georgia, serif;
      font-size: 1.55rem;
      font-weight: 700;
      letter-spacing: -0.02em;
    }
    .summary .stat .hint {
      color: var(--muted);
      font-size: 0.78rem;
      margin-top: 0.2rem;
    }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 0.75rem 1.25rem;
      margin-bottom: 0.85rem;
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
      max-height: min(70vh, 42rem);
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
    <h1>AirPatrol Lillstugan</h1>
    <p class="lede">
      Month view of controller decisions and estimated savings vs always-on boost.
      Full data: <a href="history.csv"><code>history.csv</code></a>,
      <a href="savings.csv"><code>savings.csv</code></a>.
    </p>

    <div class="month-nav">
      <button type="button" id="prev-month" aria-label="Previous month">← Previous</button>
      <div class="month-label" id="month-label">…</div>
      <button type="button" id="next-month" aria-label="Next month">Next →</button>
    </div>

    <div class="summary" id="month-summary">
      <div class="stat"><div class="label">Loading…</div><div class="value">—</div></div>
    </div>

    <h2>Daily savings</h2>
    <div class="meta" id="savings-meta">Loading savings…</div>
    <div class="panel" id="savings-wrap"><div class="empty">Loading savings…</div></div>

    <h2>Decisions</h2>
    <div class="meta" id="meta">Loading…</div>
    <div class="panel" id="table-wrap"><div class="empty">Loading decisions…</div></div>

    <footer>
      Europe/Stockholm · Savings use assumed pump kW and spot + surcharge ·
      Incomplete months sum only days already computed
    </footer>
  </main>
  <script>
    const MONTH_NAMES = [
      "January","February","March","April","May","June",
      "July","August","September","October","November","December"
    ];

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
    function stockholmNow() {
      return new Date(new Date().toLocaleString("en-US", { timeZone: "Europe/Stockholm" }));
    }
    function monthKeyFromDate(d) {
      return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0");
    }
    function shiftMonth(key, delta) {
      const [y, m] = key.split("-").map(Number);
      const dt = new Date(y, m - 1 + delta, 1);
      return monthKeyFromDate(dt);
    }
    function labelForMonth(key) {
      const [y, m] = key.split("-").map(Number);
      return MONTH_NAMES[m - 1] + " " + y;
    }
    function rowMonth(row) {
      if (row.day && /^\\d{4}-\\d{2}-\\d{2}$/.test(row.day)) return row.day.slice(0, 7);
      const ts = row.ts_stockholm || row.ts_utc || "";
      const m = ts.match(/(\\d{4})-(\\d{2})/);
      return m ? m[1] + "-" + m[2] : "";
    }
    function num(v) {
      const n = Number(v);
      return Number.isFinite(n) ? n : 0;
    }

    let allHistory = [];
    let allSavings = [];
    let availableMonths = [];
    let selectedMonth = monthKeyFromDate(stockholmNow());

    function collectMonths() {
      const set = new Set();
      allHistory.forEach(r => { const m = rowMonth(r); if (m) set.add(m); });
      allSavings.forEach(r => { const m = rowMonth(r); if (m) set.add(m); });
      const cur = monthKeyFromDate(stockholmNow());
      set.add(cur);
      return Array.from(set).sort();
    }

    function renderSummary(month) {
      const days = allSavings
        .filter(r => rowMonth(r) === month)
        .sort((a, b) => (a.day < b.day ? 1 : -1));
      let saved = 0, baseline = 0, actual = 0, kwh = 0, hoursOn = 0;
      days.forEach(d => {
        saved += num(d.saved_sek);
        baseline += num(d.baseline_sek);
        actual += num(d.actual_sek);
        const kw = num(d.pump_kw) || 1.0;
        hoursOn += num(d.hours_on);
        kwh += num(d.hours_on) * kw;
      });
      const pct = baseline > 0 ? (saved / baseline) * 100 : null;
      const decisions = allHistory.filter(r => rowMonth(r) === month).length;
      document.getElementById("month-summary").innerHTML = `
        <div class="stat">
          <div class="label">Saved</div>
          <div class="value">${pct === null ? "—" : fmtNum(pct, 1) + "%"}</div>
          <div class="hint">${days.length ? days.length + " day(s) with savings" : "No daily savings yet"}</div>
        </div>
        <div class="stat">
          <div class="label">Est. kWh used</div>
          <div class="value">${days.length ? fmtNum(kwh, 1) : "—"}</div>
          <div class="hint">${days.length ? fmtNum(hoursOn, 1) + " h heating" : "Awaiting midnight runs"}</div>
        </div>
        <div class="stat">
          <div class="label">Est. saved SEK</div>
          <div class="value">${days.length ? fmtNum(saved, 0) : "—"}</div>
          <div class="hint">vs always-on boost</div>
        </div>
        <div class="stat">
          <div class="label">Actual SEK</div>
          <div class="value">${days.length ? fmtNum(actual, 0) : "—"}</div>
          <div class="hint">baseline ${days.length ? fmtNum(baseline, 0) : "—"}</div>
        </div>
        <div class="stat">
          <div class="label">Decisions</div>
          <div class="value">${decisions}</div>
          <div class="hint">logged this month</div>
        </div>
      `;
    }

    function renderSavings(month) {
      const days = allSavings
        .filter(r => rowMonth(r) === month)
        .sort((a, b) => (a.day < b.day ? 1 : -1));
      document.getElementById("savings-meta").innerHTML = `
        <span class="pill">Days <strong>${days.length}</strong></span>
        <span class="pill"><a href="savings.csv">Download savings CSV</a></span>
      `;
      if (!days.length) {
        document.getElementById("savings-wrap").innerHTML =
          `<div class="empty">No daily savings for this month yet (computed after Stockholm midnight).</div>`;
        return;
      }
      const rows = days.map(e => `
        <tr>
          <td>${e.day || "—"}</td>
          <td>${fmtNum(e.saved_pct, 1)}%</td>
          <td>${fmtNum(e.saved_sek, 2)}</td>
          <td>${fmtNum(e.baseline_sek, 2)}</td>
          <td>${fmtNum(e.actual_sek, 2)}</td>
          <td>${fmtNum(e.hours_on, 2)}</td>
          <td>${fmtNum(e.hours_off, 2)}</td>
          <td>${fmtNum(num(e.hours_on) * (num(e.pump_kw) || 1), 2)}</td>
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
              <th>Est. kWh</th>
              <th>Assumed kW</th>
              <th>Surcharge</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      `;
    }

    function renderHistory(month) {
      const entries = allHistory.filter(r => rowMonth(r) === month);
      document.getElementById("meta").innerHTML = `
        <span class="pill">Rows <strong>${entries.length}</strong></span>
        <span class="pill">Latest <strong>${entries[0] ? (entries[0].ts_stockholm || "—") : "—"}</strong></span>
        <span class="pill"><a href="history.csv">Download decisions CSV</a></span>
      `;
      if (!entries.length) {
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">No decisions logged in this month.</div>`;
        return;
      }
      const rows = entries.map(e => `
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

    function render() {
      document.getElementById("month-label").textContent = labelForMonth(selectedMonth);
      const idx = availableMonths.indexOf(selectedMonth);
      document.getElementById("prev-month").disabled = idx <= 0;
      const cur = monthKeyFromDate(stockholmNow());
      document.getElementById("next-month").disabled =
        idx < 0 || idx >= availableMonths.length - 1 || selectedMonth >= cur;
      const url = new URL(location.href);
      url.searchParams.set("month", selectedMonth);
      history.replaceState({}, "", url);
      renderSummary(selectedMonth);
      renderSavings(selectedMonth);
      renderHistory(selectedMonth);
    }

    document.getElementById("prev-month").addEventListener("click", () => {
      const idx = availableMonths.indexOf(selectedMonth);
      if (idx > 0) {
        selectedMonth = availableMonths[idx - 1];
        render();
      }
    });
    document.getElementById("next-month").addEventListener("click", () => {
      const idx = availableMonths.indexOf(selectedMonth);
      if (idx >= 0 && idx < availableMonths.length - 1) {
        selectedMonth = availableMonths[idx + 1];
        render();
      }
    });

    async function load() {
      try {
        const [histRes, savRes] = await Promise.all([
          fetch("history.csv", { cache: "no-store" }),
          fetch("savings.csv", { cache: "no-store" }),
        ]);
        if (!histRes.ok) throw new Error("history.csv HTTP " + histRes.status);
        allHistory = parseCsv(await histRes.text());
        allSavings = savRes.ok ? parseCsv(await savRes.text()) : [];
      } catch (err) {
        document.getElementById("month-summary").innerHTML =
          `<div class="stat"><div class="label">Error</div><div class="value">—</div><div class="hint">${err}</div></div>`;
        document.getElementById("savings-wrap").innerHTML =
          `<div class="empty">Failed to load data: ${err}</div>`;
        document.getElementById("table-wrap").innerHTML =
          `<div class="empty">Failed to load data: ${err}</div>`;
        return;
      }
      availableMonths = collectMonths();
      const params = new URLSearchParams(location.search);
      const requested = params.get("month");
      if (requested && availableMonths.includes(requested)) {
        selectedMonth = requested;
      } else {
        selectedMonth = monthKeyFromDate(stockholmNow());
        if (!availableMonths.includes(selectedMonth)) {
          selectedMonth = availableMonths[availableMonths.length - 1] || selectedMonth;
        }
      }
      render();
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
