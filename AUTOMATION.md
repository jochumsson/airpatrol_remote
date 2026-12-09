# Automation guide (hourly on `main`)

Use **GitHub Actions** for the hourly control loop. It runs on **`main` only**, needs no AI tokens, and updates `docs/` for GitHub Pages.

Cursor Automations are optional and have been unreliable here (platform ERROR before the script runs). Prefer Actions.

## 1. One-time GitHub setup

1. Repo default branch = **`main`**
2. Pages: **Settings → Pages → Deploy from a branch → `main` / `/docs`**
3. Add repository secrets (**Settings → Secrets and variables → Actions**):

| Secret | Required | Purpose |
|--------|----------|---------|
| `AIRPATROL_EMAIL` | yes | AirPatrol login |
| `AIRPATROL_PASSWORD` | yes | AirPatrol password |
| `AIRPATROL_PRICE_AREA` | no | Default `SE3` |
| `AIRPATROL_PUMP_KW` | no | Default `1.0` (SEK estimate) |
| `AIRPATROL_UNIT_ID` | no | e.g. `47176` |

4. Workflow file: `.github/workflows/hourly-decide.yml`  
   - Schedule: `17,47 * * * *` (every 30 min at :17/:47 **UTC** ≈ :18/:48 Stockholm in winter)  
   - Also runnable manually via **Actions → Hourly AirPatrol decide → Run workflow**  
   - If schedules never appear: open the workflow → `…` menu → **Enable workflow**,  
     and confirm **Settings → Actions → General** allows Actions. GitHub can drop  
     top-of-hour crons; we avoid `:00`/`:01` for that reason.

## 2. Test once (manual)

1. Open https://github.com/jochumsson/airpatrol_remote/actions/workflows/hourly-decide.yml  
2. **Run workflow** → branch **`main`**  
3. Wait for the green check  
4. Confirm a new row in https://jochumsson.github.io/airpatrol_remote/ and a commit on `main` titled `Update AirPatrol decision report …`

## 3. What each run does

1. Read AirPatrol status  
2. Load thermal state from `docs/controller_state.json` on `main` (last trusted °C, heat-start time)  
3. Fetch SE spot prices → low/high vs last 24h  
4. Decide heat / off / leave (floor 9°C, maintain 14°C) using **effective** temp  
5. Apply if needed  
6. Append `docs/history.csv`  
7. At Stockholm 00:xx, append previous-day `docs/savings.csv`  
8. Commit/push `docs/` (CSV + updated `controller_state.json`) to **`main`**  

### Effective temperature history

While the unit is **off**, the sensor is trusted and stored as `last_trusted_temp_c`.  
While **heating**, the sensor often spikes; effective temp = last trusted + ~1.5°C/h since heat start (capped by sensor). That needs the state file across hours — without it, each Actions run would forget the anchor.

## 4. Cursor Automation (optional / not recommended)

If you still use Cursor Automations: repo default must be `main`. Cursor always creates a temporary working branch per run (cannot disable); `--publish-report` still writes only to `main`. Recent test runs failed inside Cursor before the shell started — use GitHub Actions instead.
