"""Benchmark the phone agent's tool calls: latency, SQL statements and memory.

Runs the real app in-process against DATABASE_URL (use Postgres), so the numbers are
server time without the internet in between. Each SQL statement is one network round
trip to a hosted database, so the report also estimates time at typical round trips.

    DATABASE_URL=postgresql://... python scripts/bench.py [iterations]
"""

import json
import os
import resource
import statistics
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import event  # noqa: E402

from app.clock import get_now  # noqa: E402
from app.config import TIMEZONE  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402

NOW = datetime(2026, 12, 8, 9, 30, tzinfo=TIMEZONE)  # Tuesday morning, Austin
RTTS_MS = (1, 5, 30)  # same region, nearby region, cross-region


def main(iterations: int) -> None:
    if engine.dialect.name != "postgresql":
        sys.exit("Point DATABASE_URL at Postgres: SQLite numbers say nothing about production.")
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    app.dependency_overrides[get_now] = lambda: NOW

    counter = {"n": 0}
    event.listen(
        engine, "before_cursor_execute", lambda *a: counter.__setitem__("n", counter["n"] + 1)
    )

    samples: dict[str, list[float]] = {}
    queries: dict[str, int] = {}

    with TestClient(app) as client:

        def tool(name: str, args: dict) -> dict:
            body = {
                "message": {
                    "type": "tool-calls",
                    "toolCallList": [
                        {"id": uuid.uuid4().hex, "function": {"name": name, "arguments": args}}
                    ],
                }
            }
            counter["n"] = 0
            start = time.perf_counter()
            entry = client.post("/voice/tools", json=body).json()["results"][0]
            samples.setdefault(name, []).append((time.perf_counter() - start) * 1000)
            queries[name] = max(queries.get(name, 0), counter["n"])
            if "error" in entry:
                raise SystemExit(f"{name} failed: {entry['error']}")
            return json.loads(entry["result"])

        for i in range(iterations):
            phone = f"512{5550000 + i:07d}"
            tool("lookup_customer", {"phone": phone})
            cust = tool(
                "save_customer",
                {
                    "first_name": "Bench",
                    "last_name": "Caller",
                    "phone": phone,
                    "street": "1200 Oak Ridge Dr",
                    "city": "Austin",
                    "state": "TX",
                    "zip_code": "78704",
                    "caller_confirmed": True,
                },
            )["customer"]
            issue = "maintenance" if i % 2 else "no_heat"  # alternate 14-day and 2-day horizons
            job = tool(
                "create_service_request",
                {
                    "customer_id": cust["customer_id"],
                    "issue_category": issue,
                    "description": "benchmark",
                    "indoor_temp_f": 64,
                    "caller_confirmed": True,
                },
            )
            windows = job["available_windows"]
            if windows:
                w = windows[i % len(windows)]
                tool(
                    "book_window",
                    {"job_id": job["job_id"], "date": w["date"], "start_hour": w["start_hour"]},
                )

    peak_rss_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    header = (
        "| Tool call | p50 | p95 | SQL statements | "
        + " | ".join(f"+ network at {r} ms RTT" for r in RTTS_MS)
        + " |"
    )
    print(header)
    print("|" + "---|" * (4 + len(RTTS_MS)))
    for name, xs in samples.items():
        xs.sort()
        p50, p95 = statistics.median(xs), xs[int(len(xs) * 0.95) - 1]
        est = " | ".join(f"~{p50 + queries[name] * r:.0f} ms" for r in RTTS_MS)
        print(f"| `{name}` | {p50:.1f} ms | {p95:.1f} ms | {queries[name]} | {est} |")
    print(
        f"\n{iterations} simulated calls, {sum(map(len, samples.values()))} tool calls. "
        f"Peak memory (whole process, incl. test client): {peak_rss_mb:.0f} MB. "
        f"Python {sys.version.split()[0]}, {engine.dialect.name} "
        f"{engine.dialect.server_version_info[0] if engine.dialect.server_version_info else ''}."
    )


if __name__ == "__main__":
    if not os.getenv("DATABASE_URL"):
        sys.exit("Set DATABASE_URL to a Postgres database that can be wiped.")
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)
