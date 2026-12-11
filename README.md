# airpatrol_remote

Small Python CLI that talks to **AirPatrol WiFi** through the same cloud API the mobile app uses (`auth.apsrvd.io` / `api.apsrvd.io`). Built so a Cursor Automation (or any cron) can:

1. Read current status  
2. Decide heat / leave / off (price + short-cycle guards)  
3. Optionally send a command  

> There is no official public AirPatrol developer API. This uses the community [`airpatrol`](https://pypi.org/project/airpatrol/) client (same stack as Home Assistant’s AirPatrol integration). AirPatrol’s terms restrict automated access without approval — use for personal experimentation and ask them if you rely on it long-term.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# edit .env with your AirPatrol app email + password
```

Never commit `.env`.

Non-secret policy lives in **`airpatrol.config.json`** (floor, hysteresis, min on/off, facility, savings, paths). Edit that file on `main` to change behaviour. Secrets stay in env only. Optional: `AIRPATROL_CONFIG=/path/to.json` or `--config`.

## Commands

### Status

```bash
python -m airpatrol_remote status
```

JSON includes room temperature, humidity, mode, setpoint, fan, swing, and `unit_id`.

### Set (manual control)

```bash
python -m airpatrol_remote set --unit-id <ID> --mode heat --temp 20
python -m airpatrol_remote set --unit-id <ID> --power off
python -m airpatrol_remote set --unit-id <ID> --mode heat --temp 20 --dry-run
```

### Decide (for Automations)

Fetches today’s spot price (SE3 by default) unless you pass `--price`:

```bash
python -m airpatrol_remote decide
python -m airpatrol_remote decide --apply --dry-run
python -m airpatrol_remote decide --price 0.70 --apply --dry-run
```

Secrets: `AIRPATROL_EMAIL`, `AIRPATROL_PASSWORD`. Everything else defaults from `airpatrol.config.json` (CLI flags still override for one-offs).

## Cursor Automation (cost test)

1. Connect this GitHub repo to Cursor.  
2. Add secrets `AIRPATROL_EMAIL` and `AIRPATROL_PASSWORD` for the Automation / Cloud Agent.  
3. Create a **manual** Automation (not hourly yet).  
4. Use a cheap model (Composer if available).  
5. Prompt (example):

```text
ONE-SHOT COST TEST — dry-run only. Do not apply live set commands.

Working directory: repo root.
1. python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
2. Confirm secrets exist without printing values:
   test -n "$AIRPATROL_EMAIL" && test -n "$AIRPATROL_PASSWORD"
3. Run: python -m airpatrol_remote status
4. Run: python -m airpatrol_remote decide --apply --dry-run
5. Never run decide without --dry-run on this first cost-test run.
6. Reply with only: (a) status JSON, (b) decide JSON including price, (c) one line noting that nothing was sent to the unit.
```

See `AUTOMATION.md` for full settings.

6. **Run once**, open Usage, note the run cost, multiply by **720** for an hourly estimate.

## Decision policy (hourly)

Designed for one wake-up per hour:

| Rule | Default | Behavior |
|------|---------|----------|
| Hard floor | `floor_c` 9 | Room ≤ 9°C → **heat now** (frost). Wins over price, hysteresis, and min-off |
| Hysteresis lower | `reheat_c` 12 | Start a new low-price boost only when room &lt; 12°C (must stay **above** floor) |
| Hysteresis upper | `maintain_c` 14 | Room ≥ 14°C → **power off** (idle) |
| Cheap heat | current spot ≤ **median of last 24h** | Below reheat → **heat** (boost 20°C); between reheat and maintain stay off if already idle |
| Expensive | current spot > **median of last 24h** | Above floor → **do not heat** / turn off |
| Min on / off | 120 / 120 | Avoid mode flips sooner than ~2 hourly cycles (**not** applied at the hard floor) |

Band order is fixed: **floor &lt; reheat ≤ maintain**. Never set `reheat_c` down to 9 — that would collapse frost into economy hysteresis. Tune in `airpatrol.config.json`. Low/high are **relative to the last 24 hours** of SE spot prices.

Idle is always **power off**. The unit’s minimum setpoint is ~16°C, so we never try to “set 14°C” on the device.

### Sensor trust / house warm-up model

AirPatrol’s room reading spikes when warm air hits the controller. The controller therefore:

- **Trusts the sensor while the unit is off** (after a short post-heat settle)
- **While heating**, estimates room temp from the last trusted off reading + `--heat-rise-per-hour` (default **1.5°C/h**, ~30 m²)
- Persists anchors in `docs/controller_state.json` between runs (`state_path` in config). That file is published to `main` with the decision report so the next Cursor/Actions run reloads trusted temp / heat-start time.

Example: trusted 13°C at heat start, 30 minutes later → estimate ≈ 13.75°C even if the sensor says 24°C.

## Decision report (CSV + GitHub Pages)

Every `decide` run appends one row to **`docs/history.csv`** (Excel / Power Query / sheets friendly), including outdoor weather from Open-Meteo (`outdoor_c`, `weather`, `wind_ms`).  
Facility weather location defaults to **Raggarön, Roslagen** (`facility_name` / `latitude` / `longitude` in config).  
`docs/index.html` is only a viewer for the **latest ~48 rows** (~2 days hourly). Full history stays in the CSV.

```bash
# record only (local docs/)
python -m airpatrol_remote decide --apply --dry-run

# record + commit/push docs/ for publishing
python -m airpatrol_remote decide --apply --dry-run --publish-report
```

Then enable **GitHub Pages**: Settings → Pages → branch **`main`** → folder **`/docs`** (not `/`).  
Page: `https://<user>.github.io/airpatrol_remote/` · raw CSV: `.../history.csv`

`--publish-report` commits `docs/` and pushes to **`main`** by default (`report_branch` in config), so Cursor Automations on throwaway agent branches still update GitHub Pages. No secrets in the CSV.

### Daily savings (midnight)

On the Stockholm **00:xx** hourly run, the controller writes **`docs/savings.csv`** for the **previous day**:

- **Baseline** = cost if the pump had run **all day** at boost \((spot + surcharge) × hours × `--pump-kw`\)
- **Actual** = same, but only for hours the decide history shows the unit **on**
- **`saved_pct`** = \((baseline - actual) / baseline\) — independent of `--pump-kw`
- **`saved_sek`** = estimate using `--pump-kw` (default 1.0) and `--price-surcharge` (default **+0.8 SEK/kWh** for moms + nät/transfer)

```bash
# force compute for a given day (testing)
python -m airpatrol_remote decide --force-daily-savings 2026-12-08 --no-fetch-price --price-band high
```

## Local smoke test

```bash
python -m airpatrol_remote status
```

If auth fails, check email/password and that the unit is already set up in the AirPatrol app. Google OAuth alone will not work — the account needs an AirPatrol email+password.

The cloud `/command` endpoint sometimes returns empty **502** responses; the CLI retries up to **2** times with slow backoff (5s, then 10s) so we do not hammer the gateway.
