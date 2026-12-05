import json
import logging

from tests.test_voice import NEW_CALLER, call


def _events(caplog, name):
    return [r.fields for r in caplog.records if r.name == "hvac" and r.getMessage() == name]


def test_each_tool_call_logs_timing_and_query_count(client, caplog):
    caplog.set_level(logging.INFO, logger="hvac")
    call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    [line] = _events(caplog, "tool_call")
    assert line["tool"] == "save_customer" and line["ok"] is True
    assert line["queries"] >= 2 and line["ms"] >= 0


def test_tool_call_logs_never_contain_caller_details(client, caplog):
    caplog.set_level(logging.INFO, logger="hvac")
    call(client, "save_customer", {**NEW_CALLER, "caller_confirmed": True})
    logged = json.dumps([r.fields for r in caplog.records if r.name == "hvac"])
    for value in ("Maria", "Lopez", "5125550199", "Oak Ridge"):
        assert value not in logged


def test_http_requests_are_logged_with_server_timing(client, caplog):
    caplog.set_level(logging.INFO, logger="hvac")
    r = client.get("/health")
    assert r.headers["Server-Timing"].startswith("app;dur=")
    [line] = _events(caplog, "http_request")
    assert line["path"] == "/health" and line["status"] == 200
