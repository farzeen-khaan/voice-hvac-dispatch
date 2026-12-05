import pytest

from app.security import check_production_config


def test_rest_api_is_open_without_api_key_configured(client):
    assert client.get("/customers").status_code == 200


def test_api_key_required_when_configured(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "k3y")
    assert client.get("/customers").status_code == 401
    assert client.get("/customers", headers={"X-API-Key": "wrong"}).status_code == 401
    assert client.get("/customers", headers={"X-API-Key": "k3y"}).status_code == 200


def test_health_and_voice_are_not_behind_the_api_key(client, monkeypatch):
    monkeypatch.setenv("API_KEY", "k3y")
    assert client.get("/health").status_code == 200
    r = client.post("/voice/tools", json={"message": {"type": "status-update"}})
    assert r.status_code == 200  # the webhook has its own secret


PROD_OK = {
    "APP_ENV": "production",
    "API_KEY": "k",
    "VAPI_WEBHOOK_SECRET": "s",
    "DATABASE_URL": "postgresql://u:p@db:5432/hvac",
}


def _env(monkeypatch, **values):
    for name in ("APP_ENV", "API_KEY", "VAPI_WEBHOOK_SECRET", "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    for name, value in values.items():
        monkeypatch.setenv(name, value)


def test_development_starts_with_nothing_configured(monkeypatch):
    _env(monkeypatch)
    check_production_config()


def test_production_starts_when_fully_configured(monkeypatch):
    _env(monkeypatch, **PROD_OK)
    check_production_config()


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"API_KEY": ""}, "API_KEY is not set"),
        ({"VAPI_WEBHOOK_SECRET": ""}, "VAPI_WEBHOOK_SECRET is not set"),
        ({"DATABASE_URL": "sqlite:///./hvac.db"}, "must point at Postgres"),
    ],
)
def test_production_refuses_to_start_when_misconfigured(monkeypatch, override, message):
    _env(monkeypatch, **{**PROD_OK, **override})
    with pytest.raises(RuntimeError, match=message):
        check_production_config()
