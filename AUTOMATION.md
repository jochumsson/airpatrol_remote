# Automation guide (hourly on `main`)

The decide job is a **GitHub Actions** workflow. Manual **Run workflow** works.

## GitHub’s own cron does NOT work here

This repo has had **zero** `schedule` runs (hours of waiting, cron edits, workflow active).
Relying on `on: schedule` is not safe for frost control. Use an **external hourly trigger** that calls the same workflow you can run manually (`workflow_dispatch`).

## 1. One-time GitHub setup

1. Default branch = **`main`**
2. Pages: **`main` / `/docs`**
3. Secrets (**Settings → Secrets and variables → Actions**):

| Secret | Required | Purpose |
|--------|----------|---------|
| `AIRPATROL_EMAIL` | yes | AirPatrol login |
| `AIRPATROL_PASSWORD` | yes | AirPatrol password |
| `AIRPATROL_PRICE_AREA` | no | Default `SE3` |
| `AIRPATROL_PUMP_KW` | no | Default `1.0` |
| `AIRPATROL_UNIT_ID` | no | e.g. `47176` |

## 2. Reliable hourly schedule (external cron → workflow_dispatch)

### A. Create a GitHub token

1. https://github.com/settings/personal-access-tokens  
2. Fine-grained PAT → only repo **`jochumsson/airpatrol_remote`**  
3. Permissions: **Actions = Read and write** (Contents can stay Read)  
4. Generate and copy the token (you will paste it into the cron service, not into this repo)

### B. Create a free cron job (e.g. cron-job.org)

1. Sign up at https://cron-job.org (or any HTTP cron)  
2. New cron job:
   - **URL:** `https://api.github.com/repos/jochumsson/airpatrol_remote/actions/workflows/hourly-decide.yml/dispatches`
   - **Schedule:** every hour (e.g. minute 5)  
   - **Request method:** `POST`  
   - **Headers:**
     - `Accept: application/vnd.github+json`
     - `Authorization: Bearer YOUR_PAT_HERE`
     - `X-GitHub-Api-Version: 2022-11-28`
     - `Content-Type: application/json`
   - **Body:** `{"ref":"main"}`
3. Save and run once (“Test”) — you should see a new Actions run with event **`workflow_dispatch`**

Equivalent local/manual trigger:

```bash
export GITHUB_TOKEN=github_pat_...
./scripts/trigger-hourly.sh
```

## 3. Confirm it works

1. After a trigger: https://github.com/jochumsson/airpatrol_remote/actions/workflows/hourly-decide.yml  
2. Green check + new commit `Update AirPatrol decision report …` on `main`  
3. New row on https://jochumsson.github.io/airpatrol_remote/

## 4. What each run does

1. Read AirPatrol status  
2. Load `docs/controller_state.json`  
3. Fetch SE spot prices → low/high vs last 24h  
4. Decide heat / off / leave (floor **9°C**, maintain **14°C**)  
5. Apply if needed  
6. Append `docs/history.csv` (+ midnight `savings.csv`)  
7. Push `docs/` to **`main`**

## 5. Optional: GitHub `schedule` backup

The workflow still contains `cron: "23 * * * *"`. Treat it as best-effort only. If a `schedule` event ever appears in the run list, fine — do not depend on it.
