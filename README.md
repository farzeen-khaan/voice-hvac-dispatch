# Voice HVAC Dispatch

[![CI](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml/badge.svg)](https://github.com/farzeen-khaan/voice-hvac-dispatch/actions/workflows/ci.yml)

Backend for an AI phone agent that answers calls for an HVAC company. A homeowner calls about a broken furnace, a gas smell or a yearly tune-up; the agent collects the details, the server decides how urgent the job is, and the job lands in a dispatch queue.

> **Status:** core domain and REST API are done (customers, service jobs, urgency triage, job lifecycle). The voice layer, scheduling and deployment are in progress; see [Roadmap](#roadmap).

## The core idea: the LLM collects facts, the server makes decisions

On a support call, an LLM is good at conversation and bad at being consistent. So the voice agent is treated as an untrusted client:

- **Urgency is never set by the agent.** It reports what the caller said (issue, indoor temperature, whether infants, elderly or medically vulnerable people are home) and [`app/triage.py`](app/triage.py) decides `emergency`, `urgent` or `routine` with plain, testable rules. Sending `urgency` in a request is rejected.
- **Every decision is explained.** Each job stores the triage reasons, e.g. `["system down (no_heat)", "indoor temperature 52F is a cold risk"]`, so a dispatcher can see why a job jumped the queue.
- **Hazards come with a safety script.** Gas smell, CO alarm and burning smell jobs return `safety_instructions` the agent must read before anything else ("leave the home now…").
- **Speech-to-text noise is normalised server-side.** `"+1 (512) 555-0199"`, `"512.555.0199"` and `"5125550199"` are the same caller; `"tx"` becomes `TX`; a 9-digit ZIP becomes ZIP+4. Bad values come back as field-level errors short enough for the agent to re-ask naturally.

### Triage rules

| Situation | Urgency |
|---|---|
| Gas smell, CO alarm, burning smell | Emergency + safety script |
| No heat / no cooling with vulnerable occupants | Emergency |
| Indoor temperature ≤ 55°F or ≥ 85°F (any issue) | Emergency |
| No heat / no cooling | Urgent |
| Active water leak | Urgent |
| Maintenance, quotes, thermostat issues, other | Routine |

The highest rule that fires wins, and every rule that fired is recorded.

## Architecture

```mermaid
flowchart LR
    caller([Caller]) -- phone --> voice["Voice agent<br/>(Phase 2)"]
    voice -- tool calls --> api
    dispatcher([Dispatcher / API client]) --> api
    subgraph FastAPI
        api["app/api.py<br/>routes"] --> services["app/services.py<br/>business rules"]
        services --> triage["app/triage.py<br/>urgency rules"]
        services --> models["app/models.py"]
    end
    models --> db[(SQLite / Postgres)]
```

Routes stay thin. All rules (one active customer per phone number, server-side triage, allowed job status moves) live in `app/services.py`, so the REST API and the voice webhook cannot disagree.

## API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/customers?phone=&last_name=` | Search customers. Phone accepts any common US format. |
| POST | `/customers` | Create. `409` if an active customer already has that phone. |
| GET | `/customers/{id}` | One customer. |
| PATCH | `/customers/{id}` | Partial update. |
| DELETE | `/customers/{id}` | Soft delete; job history is kept. |
| POST | `/jobs` | Create a service job. Urgency and reasons are computed by the server. |
| GET | `/jobs?customer_id=&status=&urgency=` | Dispatch queue with filters. |
| GET | `/jobs/{id}` | One job, including any safety instructions. |
| PATCH | `/jobs/{id}/status` | Move a job: `new → scheduled → dispatched → completed`, or `cancelled`. Illegal moves return `409`. |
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
pytest          # 58 tests: triage rules, input normalisation, API behaviour
ruff check .    # lint
```

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///./hvac.db` | Any SQLAlchemy URL. |

## Roadmap

- [x] Customers, service jobs, deterministic triage, job lifecycle, CI
- [ ] Voice agent (Vapi) with tool webhook: caller lookup, intake, read-back confirmation before saving
- [ ] Service-area check by ZIP code
- [ ] Technician-capacity booking slots, emergencies first
- [ ] Postgres, API-key auth, public deployment
- [ ] Evaluation harness that scores call transcripts (correct triage, safety script read, confirmation before save)
