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

Dry recommendation only:

```bash
python -m airpatrol_remote decide --price 1.20
```

Apply the decision:

```bash
python -m airpatrol_remote decide --price 1.20 --apply
```

Preview apply without sending:

```bash
python -m airpatrol_remote decide --price 1.20 --apply --dry-run
```

Environment variables: `AIRPATROL_EMAIL`, `AIRPATROL_PASSWORD`, optional `AIRPATROL_UNIT_ID`.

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
4. Run: python -m airpatrol_remote decide --price 1.20 --apply --dry-run
5. Never run decide without --dry-run on this first cost-test run.
6. Reply with only: (a) status JSON, (b) decide JSON, (c) one line noting that nothing was sent to the unit.
```

See `AUTOMATION.md` for full settings.

6. **Run once**, open Usage, note the run cost, multiply by **720** for an hourly estimate.

## Decision policy (v0)

- Heat if room temp &lt; `--heat-below` (default 18°C).  
- High electricity price (`--price` ≥ 1.5 SEK/kWh) suppresses mild heating.  
- Optional `--last-change-minutes-ago` enforces min on/off times to reduce short cycling (proxy for circulation / defrost stress).  
- Defrost is **not** a clear API field yet — treat short-cycle guards as a stand-in until we learn more from live payloads.

## Local smoke test

```bash
python -m airpatrol_remote status
```

If auth fails, check email/password and that the unit is already set up in the AirPatrol app. Google OAuth alone will not work — the account needs an AirPatrol email+password.

The cloud `/command` endpoint sometimes returns empty **502** responses; the CLI retries up to **2** times with slow backoff (5s, then 10s) so we do not hammer the gateway.
