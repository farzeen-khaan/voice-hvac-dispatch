"""The deploy-time scripts run only in GitHub Actions; their logic is tested here."""

import pytest

from scripts.sync_vapi import assistant_payload, find_by_name


def test_every_tool_carries_the_credential_and_live_url():
    payload = assistant_payload("https://example.vercel.app/", "cred_123")
    tools = payload["model"]["tools"]
    assert tools
    for tool in tools:
        assert tool["server"] == {
            "url": "https://example.vercel.app/voice/tools",
            "credentialId": "cred_123",
        }


@pytest.mark.parametrize("wrap", [lambda xs: xs, lambda xs: {"results": xs}])
def test_find_by_name_accepts_either_list_shape(wrap):
    listing = wrap([{"id": "a1", "name": "Other"}, {"id": "a2", "name": "Target"}])
    assert find_by_name(listing, "Target") == "a2"
    assert find_by_name(listing, "Missing") is None


def test_duplicate_names_stop_instead_of_guessing():
    with pytest.raises(SystemExit):
        find_by_name([{"id": "a", "name": "X"}, {"id": "b", "name": "X"}], "X")


def test_smoke_script_is_read_only():
    from pathlib import Path

    source = Path("scripts/smoke_live.py").read_text()
    for write_tool in ("save_customer", "create_service_request", "book_window"):
        assert write_tool not in source


def test_scripts_identify_themselves_to_cloudflare_fronted_apis():
    from pathlib import Path

    for script in ("scripts/sync_vapi.py", "scripts/smoke_live.py"):
        assert '"User-Agent"' in Path(script).read_text(), script
