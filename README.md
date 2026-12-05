# Voice HVAC Dispatch

[![CI](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml/badge.svg)](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml)

An AI phone receptionist for an HVAC company. A homeowner calls about a broken furnace, a gas smell or a yearly tune-up. The agent recognises returning callers, takes the details, checks the address is in the service area, and either dispatches a technician immediately or books an arrival window. The server, not the language model, decides how urgent the job is and which windows the caller may be offered.

The demo company is **Northwind Heating & Air** (fictional), serving real Austin, TX ZIP codes.

> **Status:** backend, triage, scheduling, the voice-tool webhook and production hardening are done and tested on SQLite and Postgres. A public deployment and the transcript evaluation harness are next; see [Roadmap](#roadmap).

## The core idea: the LLM collects facts, the server makes decisions

On a phone call, an LLM is good at conversation and bad at being consistent. So the voice agent is treated as an untrusted client:

- **Urgency is never set by the agent.** It reports what the caller said (issue, indoor temperature, whether a baby, an elderly person or someone with a medical condition is home) and [`app/triage.py`](app/triage.py) decides `emergency`, `urgent` or `routine` with plain, testable rules. Sending `urgency` is rejected.
- **Urgency drives what happens next.** Emergencies are dispatched at once and never put in the booking queue. Urgent jobs are offered only today and the next working day. Routine work is booked from tomorrow onward.
- **Every decision is explained.** Each job stores its triage reasons, e.g. `["system down (no_heat)", "indoor temperature 52F is a cold risk"]`.
- **Hazards come with a safety script.** Gas smell, CO alarm and burning smell return `safety_instructions` the agent reads word for word.
- **Nothing is saved without a read-back.** Write tools refuse to run until the agent has read the details back and the caller said yes.
- **Speech-to-text noise is normalised server-side.** `"+1 (512) 555-0199"` and `"512.555.0199"` are the same caller; `"tx"` becomes `TX`. Bad values come back as `"Please re-ask the caller for: zip_code: ZIP code must be 5 digits"`, so the agent re-asks one field instead of restarting.

### Triage rules

| Situation | Urgency | What happens |
|---|---|---|
| Gas smell, CO alarm, burning smell | Emergency | Safety script, dispatched immediately |
| No heat / no cooling with vulnerable occupants | Emergency | Dispatched immediately |
| Indoor temperature ≤ 55°F or ≥ 85°F (any issue) | Emergency | Dispatched immediately |
| No heat / no cooling | Urgent | Windows today and next working day |
| Active water leak | Urgent | Windows today and next working day |
| Maintenance, quotes, thermostat issues, other | Routine | Windows from tomorrow, up to 14 days out |

The highest rule that fires wins, and every rule that fired is recorded.

### Scheduling

- 3 technicians, Monday to Saturday, 2-hour arrival windows from 8am to 6pm (Austin time).
- A window holds as many jobs as there are technicians. On Postgres, bookings for the same window are serialised with a transaction-scoped advisory lock and capacity is re-counted inside it, so two callers can't both take the last spot. A CI test races six bookings for one remaining spot and fails if the lock is removed.
- Cancelling a job frees its spot.
- Company, ZIP codes, hours and technician count all live in [`app/config.py`](app/config.py).

## Architecture

```mermaid
flowchart LR
    caller([Caller]) -- phone --> vapi["Vapi<br/>telephony, speech, GPT-4o"]
    vapi -- "tool calls<br/>POST /voice/tools" --> voice
    dispatcher([Dispatcher / API client]) --> api
    subgraph FastAPI
        voice["app/voice.py<br/>tool webhook"] --> services
        api["app/api.py<br/>REST routes"] --> services["app/services.py<br/>business rules"]
        services --> triage["app/triage.py<br/>urgency"]
        services --> scheduling["app/scheduling.py<br/>service area, windows"]
        services --> models["app/models.py"]
    end
    models --> db[(SQLite / Postgres)]
```

The REST API and the voice webhook are two thin entry points over the same `app/services.py`, so a rule enforced for one is enforced for both. Triage and scheduling are pure functions with no database or clock, which keeps them easy to test.

## Voice agent

The webhook implements six tools:

| Tool | Purpose |
|---|---|
| `lookup_customer` | Recognise a returning caller by phone, with their open jobs |
| `check_service_area` | Check a ZIP early, before collecting everything else |
| `save_customer` | Create or update a customer (requires `caller_confirmed`) |
| `create_service_request` | Open a job; returns urgency, safety script and windows to offer (requires `caller_confirmed`) |
| `get_available_windows` | Re-list open windows |
| `book_window` | Book the window the caller picked |

The assistant (prompt plus tool schemas) is generated from the code, so the issue categories the model may send always match what the server accepts:

```bash
python scripts/build_assistant.py https://your-deployment-url
```

This writes [`vapi/assistant.json`](vapi/assistant.json) for import into Vapi. The prompt lives in [`vapi/prompt.md`](vapi/prompt.md). A test fails if the committed config drifts from the code.

## API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/customers?phone=&last_name=` | Search customers. Phone accepts any common US format. |
| POST | `/customers` | Create. `409` if an active customer already has that phone. |
| GET / PATCH / DELETE | `/customers/{id}` | Read, partial update, soft delete. |
| POST | `/jobs` | Create a service job. Urgency is computed; emergencies are dispatched. `422` outside the service area. |
| GET | `/jobs?customer_id=&status=&urgency=` | Dispatch queue with filters. |
| GET | `/jobs/{id}` | One job, including safety instructions and booked window. |
| GET | `/jobs/{id}/windows` | Windows this job may be booked into right now. |
| POST | `/jobs/{id}/book` | Book a window: `{"date": "2026-12-08", "start_hour": 10}`. |
| PATCH | `/jobs/{id}/status` | `dispatched → completed`, or `cancelled`. Illegal moves return `409`. |
| GET | `/service-area/{zip}` | Is this ZIP served? |
| POST | `/voice/tools` | Voice-tool webhook. |
| GET | `/health` | Liveness check. |

Interactive docs at `/docs` once running.

## Run it

Requires Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

Then open http://localhost:8000/docs.

```bash
pytest                                     # SQLite, no setup
TEST_DATABASE_URL=postgresql://... pytest  # same suite on Postgres, plus the booking race test
ruff check .
```

CI runs the suite on SQLite (Python 3.11, 3.12) and on Postgres 16, then builds the Docker image and smoke-tests it.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./hvac.db` | Any SQLAlchemy URL. `postgres://` and `postgresql://` URLs from hosting platforms are accepted as-is. |
| `API_KEY` | unset | When set, every REST route needs it in the `X-API-Key` header. `/health` and `/voice/*` are exempt. |
| `VAPI_WEBHOOK_SECRET` | unset | When set, `/voice/tools` needs it in the `x-vapi-secret` header or as a Bearer token. |
| `APP_ENV` | `development` | `production` (the Docker image default) refuses to start without `API_KEY`, `VAPI_WEBHOOK_SECRET` and a Postgres `DATABASE_URL`. |

## Deploy

The included `Dockerfile` runs anywhere that runs containers and reads `PORT` from the host. For example, on Railway:

1. Create a project from this GitHub repo; Railway builds the Dockerfile automatically.
2. Add a PostgreSQL service and set the app's `DATABASE_URL` to reference it.
3. Set `API_KEY` and `VAPI_WEBHOOK_SECRET` to long random values.
4. Generate a public domain and set the health check path to `/health`.
5. Run `python scripts/build_assistant.py https://<your-domain>`, import `vapi/assistant.json` into Vapi, and set the tool server secret to `VAPI_WEBHOOK_SECRET`.

## Roadmap

- [x] Customers, service jobs, deterministic triage, job lifecycle, CI
- [x] Service-area check by ZIP code
- [x] Technician-capacity arrival windows, tied to urgency
- [x] Voice-tool webhook with read-back confirmation, generated assistant config
- [x] Postgres with race-safe booking, API-key auth, production config guard, Docker image
- [ ] Public deployment and live phone number
- [ ] Evaluation harness that scores call transcripts (correct triage, safety script read, confirmation before save)
