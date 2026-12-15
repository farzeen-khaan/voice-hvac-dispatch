"""Smoke-test a live deployment. Read-only: it never writes data.

Checks the service is up, the REST API rejects unauthenticated requests, and the voice
webhook accepts the shared secret and can read the database (which also proves the
migrations ran).

    APP_URL=https://... VAPI_WEBHOOK_SECRET=... python scripts/smoke_live.py
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request


def _call(url: str, body: dict | None = None, headers: dict | None = None):
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "voice-hvac-dispatch-smoke/1.0",
            **(headers or {}),
        },
    )
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        status, raw = exc.code, exc.read()
    return status, raw, (time.perf_counter() - started) * 1000


def _tool(base: str, secret: str, name: str, args: dict) -> tuple[dict, float]:
    body = {
        "message": {
            "type": "tool-calls",
            "call": {"id": "smoke-test"},
            "toolCallList": [
                {"id": f"smoke-{name}", "function": {"name": name, "arguments": args}}
            ],
        }
    }
    status, raw, ms = _call(f"{base}/voice/tools", body, {"Authorization": f"Bearer {secret}"})
    assert status == 200, f"{name}: HTTP {status} {raw[:200]!r}"
    entry = json.loads(raw)["results"][0]
    assert "error" not in entry, f"{name}: {entry['error']}"
    return json.loads(entry["result"]), ms


def wait_for_version(base: str, expected: str, timeout_s: int = 600) -> None:
    """Block until the live service reports the expected commit (the push is deployed)."""
    deadline = time.monotonic() + timeout_s
    seen = None
    while time.monotonic() < deadline:
        status, raw, _ = _call(f"{base}/health")
        if status == 200:
            seen = json.loads(raw).get("version")
            if seen == expected:
                print(f"ok  live version is {expected}")
                return
        time.sleep(15)
    raise AssertionError(f"live version still {seen!r} after {timeout_s}s, expected {expected!r}")


def main() -> None:
    base = os.environ["APP_URL"].rstrip("/")
    secret = os.environ["VAPI_WEBHOOK_SECRET"]
    if expected := os.getenv("EXPECT_VERSION"):
        wait_for_version(base, expected[:7])

    status, raw, ms = _call(f"{base}/health")
    assert status == 200 and json.loads(raw)["status"] == "ok", f"health: {status} {raw!r}"
    print(f"ok  health                      {ms:6.0f} ms (first request may include a cold start)")

    status, _, _ = _call(f"{base}/customers")
    assert status == 401, f"REST API without key returned {status}, expected 401"
    print("ok  REST API rejects missing key")

    status, _, _ = _call(f"{base}/voice/tools", {"message": {"type": "status-update"}})
    assert status == 401, f"webhook without secret returned {status}, expected 401"
    print("ok  webhook rejects missing secret")

    res, ms = _tool(base, secret, "check_service_area", {"zip_code": "78701"})
    assert res["served"] is True
    print(f"ok  check_service_area          {ms:6.0f} ms")

    res, ms = _tool(base, secret, "lookup_customer", {"phone": "2125550100"})
    assert "found" in res
    print(f"ok  lookup_customer (DB read)   {ms:6.0f} ms")


if __name__ == "__main__":
    try:
        main()
    except AssertionError as exc:
        sys.exit(f"FAIL {exc}")
