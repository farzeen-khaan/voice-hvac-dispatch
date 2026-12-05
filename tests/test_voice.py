import json

import pytest

from tests.conftest import VALID_CUSTOMER

NEW_CALLER = {k: v for k, v in VALID_CUSTOMER.items() if k != "email"}


def call(client, name, args, *, as_string=False, headers=None):
    """Send one tool call the way the voice platform does; return (ok, payload)."""
    body = {
        "message": {
            "type": "tool-calls",
            "toolCallList": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(args) if as_string else args,
                    },
                }
            ],
        }
    }
    r = client.post("/voice/tools", json=body, headers=headers or {})
    assert r.status_code == 200, r.text
    [entry] = r.json()["results"]
    assert entry["toolCallId"] == "call_1"
    if "error" in entry:
        return False, entry["error"]
    return True, json.loads(entry["result"])


def test_full_call_new_caller_urgent_job(client):
    ok, res = call(client, "lookup_customer", {"phone": "512 555 0199"})
    assert ok and res == {"found": False}

    ok, res = call(client, "check_service_area", {"zip_code": "78704"})
    assert ok and res["served"] is True

    ok, res = call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    assert ok and res["saved"]
    customer_id = res["customer"]["customer_id"]

    ok, res = call(
        client,
        "create_service_request",
        {
            "customer_id": customer_id,
            "issue_category": "no_heat",
            "equipment_type": "furnace",
            "description": "Furnace blowing cold air",
            "indoor_temp_f": 61,
            "caller_confirmed": True,
        },
    )
    assert ok and res["urgency"] == "urgent"
    assert len(res["available_windows"]) == 3
    first = res["available_windows"][0]
    assert first["say"] == "Tuesday December 8, between 10am and 12pm"

    ok, res = call(
        client,
        "book_window",
        {"job_id": res["job_id"], "date": first["date"], "start_hour": first["start_hour"]},
    )
    assert ok and res["job"]["status"] == "scheduled"

    # Calling back later: recognised, with the open job listed
    ok, res = call(client, "lookup_customer", {"phone": "+1 (512) 555-0199"})
    assert ok and res["found"]
    assert res["open_jobs"][0]["arrival_window"] == first["say"]


def test_emergency_returns_safety_script_and_no_windows(client, customer):
    ok, res = call(
        client,
        "create_service_request",
        {
            "customer_id": customer["id"],
            "issue_category": "co_alarm",
            "description": "CO alarm going off",
            "caller_confirmed": True,
        },
    )
    assert ok and res["urgency"] == "emergency"
    assert "fresh air" in res["safety_instructions"]
    assert "dispatched now" in res["next_step"]
    assert "available_windows" not in res


@pytest.mark.parametrize("tool", ["save_customer", "create_service_request"])
def test_writes_require_caller_confirmation(client, tool):
    ok, err = call(client, tool, {**NEW_CALLER})
    assert not ok and "Read every detail back" in err
    assert client.get("/customers").json() == []


def test_validation_errors_name_the_field_to_reask(client):
    ok, err = call(
        client, "save_customer", {**NEW_CALLER, "zip_code": "787", "caller_confirmed": True}
    )
    assert not ok
    assert err.startswith("Please re-ask the caller for:")
    assert "zip_code" in err


def test_domain_errors_become_sentences(client, customer):
    ok, err = call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    assert not ok and "already exists" in err
    ok, err = call(
        client, "book_window", {"job_id": "nope", "date": "2026-12-08", "start_hour": 10}
    )
    assert not ok and err == "Job nope not found."


def test_out_of_area_customer_cannot_open_a_job(client):
    ok, res = call(
        client, "save_customer", {**NEW_CALLER, "zip_code": "78664", "caller_confirmed": True}
    )
    assert ok and res["customer"]["in_service_area"] is False
    ok, err = call(
        client,
        "create_service_request",
        {
            "customer_id": res["customer"]["customer_id"],
            "issue_category": "maintenance",
            "description": "tune up",
            "caller_confirmed": True,
        },
    )
    assert not ok and "outside our service area" in err


def test_string_arguments_are_accepted(client):
    ok, res = call(client, "check_service_area", {"zip_code": "78701"}, as_string=True)
    assert ok and res["served"]


def test_unknown_tool_and_bad_arguments(client):
    ok, err = call(client, "delete_everything", {})
    assert not ok and "Unknown tool" in err
    ok, err = call(client, "check_service_area", {"zip": "78701"})
    assert not ok and "Bad arguments" in err


def test_other_message_types_are_acknowledged(client):
    r = client.post("/voice/tools", json={"message": {"type": "status-update"}})
    assert r.status_code == 200 and r.json() == {}


def test_secret_is_enforced_when_configured(client, monkeypatch):
    monkeypatch.setenv("VAPI_WEBHOOK_SECRET", "s3cret")
    body = {"message": {"type": "status-update"}}
    assert client.post("/voice/tools", json=body).status_code == 401
    assert (
        client.post("/voice/tools", json=body, headers={"x-vapi-secret": "nope"}).status_code == 401
    )
    assert (
        client.post("/voice/tools", json=body, headers={"x-vapi-secret": "s3cret"}).status_code
        == 200
    )
    bearer = {"Authorization": "Bearer s3cret"}
    assert client.post("/voice/tools", json=body, headers=bearer).status_code == 200


def test_committed_assistant_config_matches_the_code():
    """Regenerate vapi/assistant.json if this fails: python scripts/build_assistant.py"""
    from pathlib import Path

    from scripts.build_assistant import build

    committed = json.loads(Path("vapi/assistant.json").read_text())
    assert committed == build("https://YOUR-DEPLOYMENT-URL")
