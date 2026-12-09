# Automation guide (cheap hourly)

> **Branching:** Repo default + Pages + report publish are all **`main`** only.
> Cursor Automations still create a temporary working branch per run (platform behavior; cannot disable).
> `--publish-report` writes **only** to `main`. If a test run shows ERROR in ~seconds with no output, re-trigger — that is a Cursor bootstrap failure, not the decide script.

## 1. Check in the code

Work on **`main`**. After changing the default branch in GitHub:

1. **Settings → General → Default branch** → `main`  
2. Enable GitHub Pages: **Settings → Pages → Deploy from a branch**  
   - Branch: **`main`**  
   - Folder: **`/docs`** (not `/` — `/` shows the README)

Secrets (Cloud Agent / Automation, all repos or this env):

| Name | Purpose |
|------|---------|
| `AIRPATROL_EMAIL` | AirPatrol login |
| `AIRPATROL_PASSWORD` | AirPatrol password |
| `AIRPATROL_PRICE_AREA` | Optional, default `SE3` |
| `AIRPATROL_PUMP_KW` | Optional, default `1.0` (SEK estimate only) |
| `AIRPATROL_UNIT_ID` | Optional, `47176` |
| `AIRPATROL_REPORT_BRANCH` | Optional, default `main` (Pages source branch) |

## 2. One-shot cost test (do this before hourly)

**Settings**

- Trigger: **Manual** (once)  
- Repo: `jochumsson/airpatrol_remote`  
- Branch: **`main`**  
- Model: **Composer** (or the cheapest listed model)  
- Spend limit: low (e.g. $5)

**Prompt (dry-run cost probe — does not update the public report)**

```text
Do only this. No explanations beyond the final line.

cd $REPO_ROOT || cd .
python3 -m venv .venv && . .venv/bin/activate && pip -q install -r requirements.txt
test -n "$AIRPATROL_EMAIL" && test -n "$AIRPATROL_PASSWORD"
python -m airpatrol_remote decide --apply --dry-run
echo DONE
```

Then open **Cursor → Usage**, note the run cost, estimate monthly: **`cost × 720`**.

## 3. Hourly Automation (only if cost is acceptable)

**Settings**

- Trigger: **Schedule → cron `0 * * * *`** (top of hour; Cursor uses UTC unless `CRON_TZ=...` is accepted)  
- Repo: `jochumsson/airpatrol_remote`  
- Branch: **`main`**  
- Model: **Composer / cheapest** every time  
- Keep the prompt tiny (below)

**Prompt (live apply + report publish)**

```text
Run exactly these commands. Do not analyze. Reply with one line only: ACTION=<heat|off|leave> SAVED_TODAY=<yes|no>.

python3 -m venv .venv && . .venv/bin/activate && pip -q install -r requirements.txt
python -m airpatrol_remote decide --apply --publish-report
```

What that does each hour:

1. Read AirPatrol status  
2. Fetch SE spot prices → low/high vs last 24h  
3. Decide heat / off / leave (floor 10°C, maintain 12°C)  
4. Apply if needed  
5. Append `docs/history.csv`  
6. At Stockholm 00:xx, append previous-day `docs/savings.csv`  
7. Commit `docs/` and push to **`main`** (`AIRPATROL_REPORT_BRANCH`) so GitHub Pages updates — even when the agent is on a temporary `cursor/bc-...` branch  

## 4. How to keep token cost low

- Prefer **Composer** (or cheapest model); never Opus/Sonnet for this loop.  
- Keep the prompt **command-only**; forbid long summaries.  
- Avoid asking the agent to “review”, “explain”, or dump full JSON every hour.  
- `--publish-report` needs git **push** rights to `main` in the Automation environment.  
- If hourly AI cost is still too high: run the same two shell lines on a tiny always-on host / cron (no LLM). The CLI does not need an AI model.

## 5. Safer first live hour

Use this prompt once (manual) before enabling the schedule:

```text
Run exactly these commands. Reply with one line: ACTION=...

python3 -m venv .venv && . .venv/bin/activate && pip -q install -r requirements.txt
python -m airpatrol_remote decide --apply
```

Confirm the unit did what you expect in the AirPatrol app, then switch to the hourly prompt with `--publish-report`.
