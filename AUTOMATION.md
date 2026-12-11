# Overnight control: Cursor + GitHub Actions (both)

Goal: keep the unused house above frost with **two independent clocks**. Either path runs the same command and publishes to **`main`**.

| Path | Role | Schedule (UTC) | Stockholm winter (CET) |
|------|------|----------------|-------------------------|
| **Cursor Automation** | Primary | `5,35 * * * *` | ~:06 / :36 |
| **GitHub Actions** | Backup | `17,47 * * * *` | ~:18 / :48 |

Staggered on purpose so they rarely push `docs/` at the same second. Double runs in one hour are OK (decide is mostly idempotent).

---

## A. Cursor Automation (do this now)

Open: https://cursor.com/automations/097ef480-f3d7-11f1-a83f-1254d1a6b4db  
(**Lillstugan Automation** — already enabled)

1. **Enabled:** on  
2. **Repo:** `jochumsson/airpatrol_remote` (Cloud Environment → uses **default branch `main`**)  
3. **Trigger:** Scheduled → cron:

```text
5,35 * * * *
```

(optional if accepted: `CRON_TZ=Europe/Stockholm 5,35 * * * *`)

4. **Model:** cheapest Composer  
5. **Secrets** (Automation / Cloud env): `AIRPATROL_EMAIL`, `AIRPATROL_PASSWORD`  
6. **Prompt** (replace entirely with this — command-only):

```text
Run exactly these commands. Do not analyze. Reply with one line only: ACTION=<heat|off|leave> SAVED_TODAY=<yes|no>.

python3 -m venv .venv && . .venv/bin/activate && pip -q install -r requirements.txt
export AIRPATROL_STATE_PATH=docs/controller_state.json
export AIRPATROL_REPORT_BRANCH=main
python -m airpatrol_remote decide --apply --publish-report
```

Keep the `AIRPATROL_STATE_PATH` export (or rely on the code default `docs/controller_state.json`). Without that file, Cursor trusts a heat-spiked sensor (~18°C) and turns heat off wrongly.

7. Save. Prefer waiting for the scheduled `:05`/`:35` run over another Test (Tests can race a just-started heat cycle).

Cursor always uses a temp working branch; `--publish-report` still updates **`main`**.

---

## B. GitHub Actions (backup — already on `main`)

Workflow: `.github/workflows/hourly-decide.yml`  
https://github.com/jochumsson/airpatrol_remote/actions/workflows/hourly-decide.yml

1. Confirm workflow is **active** / not showing **Enable workflow**  
2. Secrets: `AIRPATROL_EMAIL`, `AIRPATROL_PASSWORD` (same as above)  
3. Schedule on `main`: `17,47 * * * *` (UTC)  
4. Manual **Run workflow** still works if you need it  

GitHub’s `schedule` has been unreliable on this repo; leave it on as backup.

---

## C. What each successful run does

1. Read AirPatrol status  
2. Load `docs/controller_state.json`  
3. Spot price vs last 24h → low/high  
4. Decide: floor **9°C** / hysteresis upper (maintain) **14°C** / lower (reheat) **12°C**; min on/off **120** min  
5. Apply if needed  
6. Append `docs/history.csv` (+ midnight savings)  
7. Push `docs/` to **`main`** (Pages)

---

## D. Overnight checklist

- [ ] Cursor Automation prompt + cron `5,35 * * * *` saved  
- [ ] Cursor secrets present  
- [ ] GitHub workflow active + secrets present  
- [ ] After first Cursor or Actions run: https://jochumsson.github.io/airpatrol_remote/ shows a new row  

If Cursor boots ERROR again and GitHub `schedule` stays silent, use **Run workflow** manually until morning.
