"""Query budgets for the phone agent's hot path.

On a hosted database every query is a network round trip, and on a live call round
trips become silence. These limits fail CI if a change adds queries to a tool call,
and they must hold however much data or booking horizon there is.
"""

import pytest

from tests.test_voice import NEW_CALLER, call

# Maximum SQL statements per tool call. Write tools spend 2 on idempotency (claim the
# toolCallId, store the result); Postgres spends 1 more on the booking lock.
BUDGET = {
    "lookup_customer": 2,
    "save_customer": 4,
    "create_service_request": 5,
    "book_window": 6,
}


@pytest.fixture
def caller(client):
    ok, res = call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    assert ok
    return res["customer"]["customer_id"]


def _request(client, customer_id, issue, temp=None):
    args = {
        "customer_id": customer_id,
        "issue_category": issue,
        "description": "budget test",
        "caller_confirmed": True,
    }
    if temp is not None:
        args["indoor_temp_f"] = temp
    return call(client, "create_service_request", args)


def test_save_customer_budget(client, queries):
    queries.reset()
    ok, _ = call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    assert ok
    assert queries.count <= BUDGET["save_customer"]


@pytest.mark.parametrize(("issue", "temp"), [("no_heat", 62), ("maintenance", None)])
def test_create_service_request_budget_is_independent_of_horizon(
    client, queries, caller, issue, temp
):
    # Routine jobs look 14 days ahead, urgent ones 2 days: the cost must be the same.
    queries.reset()
    ok, res = _request(client, caller, issue, temp)
    assert ok and res["available_windows"]
    assert queries.count <= BUDGET["create_service_request"]


def test_lookup_budget_does_not_grow_with_job_history(client, queries, caller):
    for _ in range(25):
        ok, res = _request(client, caller, "maintenance")
        ok, _ = call(
            client,
            "book_window",
            {
                "job_id": res["job_id"],
                "date": res["available_windows"][0]["date"],
                "start_hour": res["available_windows"][0]["start_hour"],
            },
        )
        assert ok
    queries.reset()
    ok, res = call(client, "lookup_customer", {"phone": NEW_CALLER["phone"]})
    assert ok and len(res["open_jobs"]) == 25
    assert queries.count <= BUDGET["lookup_customer"]


def test_book_window_budget(client, queries, caller):
    ok, res = _request(client, caller, "no_heat", 62)
    first = res["available_windows"][0]
    queries.reset()
    ok, _ = call(
        client,
        "book_window",
        {
            "job_id": res["job_id"],
            "date": first["date"],
            "start_hour": first["start_hour"],
        },
    )
    assert ok
    assert queries.count <= BUDGET["book_window"]
