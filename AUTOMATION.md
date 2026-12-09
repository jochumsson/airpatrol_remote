# One-shot Automation checklist

Use this after secrets are set. Do **not** enable hourly until you know the per-run cost.

## Secrets

| Name | Value |
|------|--------|
| `AIRPATROL_EMAIL` | AirPatrol app email |
| `AIRPATROL_PASSWORD` | AirPatrol app password |

Optional: `AIRPATROL_UNIT_ID` if you have more than one unit.

## Suggested Automation settings

- Trigger: **Manual** / Run once  
- Repo: `jochumsson/airpatrol_remote`  
- Model: cheapest first-party (Composer)  
- On-demand spend limit: low (e.g. $5) while testing  

## Prompt

```text
Working directory is the repo root.
1. python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
2. Ensure AIRPATROL_EMAIL and AIRPATROL_PASSWORD are set from secrets.
3. Run: python -m airpatrol_remote status
4. Run: python -m airpatrol_remote decide --price 1.20 --apply --dry-run
5. Do not send live set commands on this first run.
6. Reply with the JSON from status + decide, and nothing else.
```

## After the run

1. Open Cursor **Usage**  
2. Note cost of this Automation run  
3. Estimate monthly hourly cost: `cost × 720`  
4. Only then consider a schedule
