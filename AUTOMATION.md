# One-shot Automation checklist

Use this after secrets are set. Do **not** enable hourly until you know the per-run cost.

## Secrets

| Name | Value |
|------|--------|
| `AIRPATROL_EMAIL` | AirPatrol app email |
| `AIRPATROL_PASSWORD` | AirPatrol app password |

Optional: `AIRPATROL_UNIT_ID` (live unit id is `47176` if you want to pin it).

## Suggested Automation settings

- Trigger: **Manual** / Run once (no schedule)  
- Repo: `jochumsson/airpatrol_remote`  
- Model: **Composer** (or cheapest first-party / Auto)  
- Tools / environment: Cloud Agent with repo secrets  
- On-demand spend limit: low (e.g. $5) while testing  
- Do **not** enable hourly yet

## Prompt (paste as-is)

```text
ONE-SHOT COST TEST — dry-run only. Do not apply live set commands.

Working directory: repo root.
1. python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
2. Confirm secrets exist without printing values:
   test -n "$AIRPATROL_EMAIL" && test -n "$AIRPATROL_PASSWORD"
3. Run: python -m airpatrol_remote status
4. Run: python -m airpatrol_remote decide --apply --dry-run --publish-report
   (auto-fetches SE spot price; records docs/history.json; commits/pushes the HTML report)
5. Never run decide without --dry-run on this first cost-test run.
6. Reply with only: (a) status JSON, (b) decide JSON including price, (c) report/publish result, (d) one line noting that nothing was sent to the unit.
```

## After the run

1. Open Cursor **Usage**  
2. Note cost of this Automation run  
3. Estimate monthly hourly cost: `cost × 720`  
4. Only then consider a schedule
