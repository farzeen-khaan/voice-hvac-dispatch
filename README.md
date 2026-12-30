# Voice HVAC Dispatch

[![CI](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml/badge.svg)](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml)

An AI phone receptionist for an HVAC company. A homeowner calls about a broken furnace, a gas smell or a yearly tune-up. The agent recognises returning callers, takes the details, checks the address is in the service area, and either dispatches a technician immediately or books an arrival window. The server, not the language model, decides how urgent the job is and which windows the caller may be offered.

The demo company is **Northwind Heating & Air** (fictional), serving real Austin, TX ZIP codes.

**Live API:** https://voice-hvac-dispatch.vercel.app/docs · **Health:** https://voice-hvac-dispatch.vercel.app/health

> **Status:** the backend is deployed on Vercel and Neon, and tested on SQLite and Postgres. Every push to `main` is smoke-tested live. The REST routes that hold customer data need an API key. A public phone number and the transcript evaluation harness are next; see [Roadmap](#roadmap).

## The core idea: the LLM collects facts, the server makes decisions

On a phone call, an LLM is good at conversation and bad at being consistent. So the voice agent is treated as an untrusted client:

- **Urgency is never set by the agent.** It reports what the caller said (issue, indoor temperature, whether a baby, an elderly person or someone with a medical condition is home) and [`app/triage.py`](app/triage.py) decides `emergency`, `urgent` or `routine` with plain, testable rules. Sending `urgency` is rejected.
- **Urgency drives what happens next.** Emergencies are dispatched at once and never put in the booking queue. Urgent jobs are offered only today and the next working day. Routine work is booked from tomorrow onward.
- **Every decision is explained.** Each job stores its triage reasons, e.g. `["system down (no_heat)", "indoor temperature 52F is a cold risk"]`.
- **Hazards come with a safety script.** Gas smell, CO alarm and burning smell return `safety_instructions` the agent reads word for word.
- **Customer and job details are never saved without a read-back.** `save_customer` and `create_service_request` refuse to run until the agent has read the details back and the caller said yes.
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
| GET | `/health` | Liveness check, with the deployed commit. |

Interactive docs at `/docs` once running.

## Performance and reliability

On a phone call, server time is silence. The hot path is designed around one number: **SQL round trips per tool call**, because each one crosses the network to a hosted database.

Measured with [`scripts/bench.py`](scripts/bench.py): 300 simulated calls (1,065 tool calls) against Postgres 16, server time only:

| Tool call | p50 | p95 | SQL statements | + network at 1 ms RTT | + network at 30 ms RTT |
|---|---|---|---|---|---|
| `lookup_customer` | 6.3 ms | 8.5 ms | 1 | ~7 ms | ~36 ms |
| `save_customer` | 11.7 ms | 15.6 ms | 4 | ~16 ms | ~132 ms |
| `create_service_request` | 13.8 ms | 17.7 ms | 5 | ~19 ms | ~164 ms |
| `book_window` | 14.0 ms | 17.1 ms | 6 | ~20 ms | ~194 ms |

Peak memory for the whole process: about 80 MB.

What keeps it there:

- **One query for capacity, whatever the horizon.** The first version counted bookings window by window: 62 statements for a routine request looking 14 days ahead (about 1.9 s of round trips across regions). It now groups all windows in a single query: 5 statements in total, the same for a 2-day or 14-day horizon.
- **Query budgets in CI.** [`tests/test_query_budgets.py`](tests/test_query_budgets.py) fails the build if a change adds a statement to any tool call, or if lookup cost grows with a customer's job history.
- **No per-transaction setup cost.** The statement time limit is a database role setting (migration 0003), not a `SET` before every transaction.

Correctness under concurrency and failure:

| Risk | Guard | Proof |
|---|---|---|
| Two callers take the last spot in a window | Transaction-scoped advisory lock per window, capacity re-counted inside it | 6 threads race for 1 spot on Postgres: exactly 1 wins. Fails with the lock removed. |
| Two calls register the same phone at once | Partial unique index on active phone numbers | 6 threads race: exactly 1 customer. Fails with the index removed. |
| Voice platform re-delivers a tool call after a slow response | Write tools claim their `toolCallId`; a repeat returns the stored result | A retried booking returns success instead of "already scheduled"; a retried request opens one job, not two. |
| A slow query leaves the caller in silence | 3 s statement timeout; the agent gets a spoken fallback | Postgres test: `pg_sleep(5)` is cancelled in under 2 s. |
| Bad data from a future code path | CHECK constraints on enums, temperature range and window completeness | Writing half a window is rejected by the database itself. |
| Schema drift between code and database | Alembic migrations; tests fail if models and migrations disagree or a downgrade breaks | Upgrade, compare, downgrade and re-upgrade on SQLite and Postgres in CI. |

**Observability:** one JSON log line per tool call and per HTTP request, with call ID, duration and statement count. Arguments and results are never logged, because they contain callers' names, phone numbers and addresses; a test enforces this. Responses carry a `Server-Timing` header.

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
TEST_DATABASE_URL=postgresql://... pytest  # same suite on Postgres, plus race, timeout and migration tests
DATABASE_URL=postgresql://... python scripts/bench.py   # benchmark (wipes that database)
ruff check .
```

CI runs the suite on SQLite (Python 3.11, 3.12) and on Postgres 16, then builds the Docker image and smoke-tests it.

### Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./hvac.db` | Any SQLAlchemy URL. `postgres://` and `postgresql://` URLs from hosting platforms are accepted as-is. |
| `API_KEY` | unset | When set, every REST route needs it in the `X-API-Key` header. `/health` and `/voice/*` are exempt. |
| `VAPI_WEBHOOK_SECRET` | unset | When set, `/voice/tools` needs it in the `x-vapi-secret` header or as a Bearer token. |
| `APP_ENV` | `development` | `production` (the Docker image default) refuses to start or migrate without `API_KEY`, `VAPI_WEBHOOK_SECRET` and a Postgres `DATABASE_URL`. In development, tables are created automatically; in production, Alembic owns the schema. |

## Deploy

### Vercel + Neon (serverless, free tier)

1. Create a Neon project in a US East region and copy the **pooled** connection string.
2. Import this repo into Vercel and set `APP_ENV=production`, `DATABASE_URL`, `API_KEY` and `VAPI_WEBHOOK_SECRET`.
3. Deploy. The build runs `alembic upgrade head` before the new version takes traffic (see `[tool.vercel.scripts]` in `pyproject.toml`), and Vercel serves the FastAPI `app` from `app/main.py`.
4. In Vapi, create a **Bearer Token** custom credential whose token is `VAPI_WEBHOOK_SECRET`.
5. In GitHub, set repository variables `APP_URL` and `VAPI_CREDENTIAL_ID`, and secrets `VAPI_WEBHOOK_SECRET` and `VAPI_API_KEY` (a private Vapi key).

From then on, every push to `main` runs the [Live workflow](.github/workflows/live.yml): it waits until `/health` reports the pushed commit as the deployed version, smoke-tests the live service read-only ([`scripts/smoke_live.py`](scripts/smoke_live.py): health, both auth guards, a database read) and then creates or updates the Vapi assistant from the code ([`scripts/sync_vapi.py`](scripts/sync_vapi.py)). The assistant is never edited by hand, so prompt and tool changes ship with a normal push.

Both services scale to zero on the free tier, so the first call after a quiet period pays a cold start of roughly a second or two. Warm calls follow the table above.

### Any container host

The `Dockerfile` migrates and then starts uvicorn on `$PORT`, so it runs on Railway, Render, Fly.io or Cloud Run with the same four variables and a health check on `/health`. CI builds and smoke-tests the image on every push.

## Roadmap

- [x] Customers, service jobs, deterministic triage, job lifecycle, CI
- [x] Service-area check by ZIP code
- [x] Technician-capacity arrival windows, tied to urgency
- [x] Voice-tool webhook with read-back confirmation, generated assistant config
- [x] Postgres with race-safe booking, API-key auth, production config guard, Docker image
- [x] Query budgets, idempotent tool calls, statement timeouts, migrations, structured logs, benchmark
- [x] Public deployment, live smoke tests and assistant sync on every push
- [ ] Public phone number
- [ ] Evaluation harness that scores call transcripts (correct triage, safety script read, confirmation before save)

## Licence

[MIT](LICENSE)
