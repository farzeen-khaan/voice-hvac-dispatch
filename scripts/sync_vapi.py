"""Create or update the Vapi assistant from the code (configuration as code).

The assistant is found by name and PATCHed if it exists, otherwise created, so running
this any number of times leaves exactly one assistant matching the repo.

    APP_URL=https://... VAPI_API_KEY=... VAPI_CREDENTIAL_ID=... python scripts/sync_vapi.py

VAPI_CREDENTIAL_ID is a Bearer Token credential (created in the Vapi dashboard) whose
token is this app's VAPI_WEBHOOK_SECRET. Vapi attaches it to every tool call.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.build_assistant import build  # noqa: E402

API = "https://api.vapi.ai"
# Cloudflare in front of the Vapi API rejects Python's default "Python-urllib" agent
# (403, error code 1010), so identify the client explicitly.
USER_AGENT = "voice-hvac-dispatch-sync/1.0"


def assistant_payload(app_url: str, credential_id: str) -> dict:
    payload = build(app_url)
    for tool in payload["model"]["tools"]:
        tool["server"]["credentialId"] = credential_id
    return payload


def find_by_name(listing, name: str) -> str | None:
    """The list endpoint's shape isn't documented: accept a list or {"results": [...]}."""
    items = listing.get("results", []) if isinstance(listing, dict) else listing
    matches = [a["id"] for a in items if a.get("name") == name]
    if len(matches) > 1:
        sys.exit(f"{len(matches)} assistants are named {name!r}; delete extras in Vapi first.")
    return matches[0] if matches else None


def _request(method: str, path: str, key: str, body: dict | None = None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")
    except urllib.error.HTTPError as exc:
        sys.exit(f"Vapi {method} {path} failed: {exc.code} {exc.read().decode()[:500]}")


def main() -> None:
    missing = [n for n in ("APP_URL", "VAPI_API_KEY", "VAPI_CREDENTIAL_ID") if not os.getenv(n)]
    if missing:
        sys.exit("Missing: " + ", ".join(missing))
    key = os.environ["VAPI_API_KEY"]
    payload = assistant_payload(os.environ["APP_URL"], os.environ["VAPI_CREDENTIAL_ID"])

    existing = find_by_name(_request("GET", "/assistant?limit=1000", key), payload["name"])
    if existing:
        result = _request("PATCH", f"/assistant/{existing}", key, payload)
        print(f"Updated assistant {result['id']} ({payload['name']})")
    else:
        result = _request("POST", "/assistant", key, payload)
        print(f"Created assistant {result['id']} ({payload['name']})")


if __name__ == "__main__":
    main()
