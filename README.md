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
Install deps with: pip install -r requirements.txt
Export AIRPATROL_EMAIL and AIRPATROL_PASSWORD from secrets.
Run: python -m airpatrol_remote decide --price 1.20 --apply --dry-run
Then run without --dry-run only if the decision looks sane.
Reply with the JSON output and a one-line summary of cost-relevant work done.
```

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

If auth fails, check email/password and that the unit is already set up in the AirPatrol app.
