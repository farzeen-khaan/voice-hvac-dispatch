from tests.conftest import VALID_CUSTOMER

# ---- customers ----------------------------------------------------------------


def test_health(client, monkeypatch):
    assert client.get("/health").json() == {"status": "ok", "version": "dev"}
    monkeypatch.setenv("VERCEL_GIT_COMMIT_SHA", "abc1234def5678")
    assert client.get("/health").json() == {"status": "ok", "version": "abc1234"}


def test_home_page_leads_to_the_docs(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/docs"
    assert client.get("/docs").status_code == 200


def test_create_customer_normalises_fields(customer):
    assert customer["phone"] == "5125550199"
    assert customer["state"] == "TX"
    assert customer["id"]


def test_invalid_customer_reports_the_bad_field(client):
    r = client.post("/customers", json={**VALID_CUSTOMER, "zip_code": "123"})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"][-1] == "zip_code"


def test_unknown_fields_rejected(client):
    r = client.post("/customers", json={**VALID_CUSTOMER, "is_admin": True})
    assert r.status_code == 422


def test_duplicate_phone_is_conflict_in_any_format(client, customer):
    r = client.post("/customers", json={**VALID_CUSTOMER, "phone": "+1 512-555-0199"})
    assert r.status_code == 409


def test_lookup_by_phone_accepts_any_format(client, customer):
    r = client.get("/customers", params={"phone": "512.555.0199"})
    assert [c["id"] for c in r.json()] == [customer["id"]]
    assert client.get("/customers", params={"phone": "2125550100"}).json() == []


def test_lookup_with_garbage_phone_is_422(client):
    assert client.get("/customers", params={"phone": "12"}).status_code == 422


def test_partial_update_changes_only_sent_fields(client, customer):
    r = client.patch(f"/customers/{customer['id']}", json={"unit": "Apt 4B"})
    assert r.status_code == 200
    body = r.json()
    assert body["unit"] == "Apt 4B"
    assert body["street"] == customer["street"]


def test_update_to_taken_phone_is_conflict(client, customer):
    other = client.post("/customers", json={**VALID_CUSTOMER, "phone": "2125550100"}).json()
    r = client.patch(f"/customers/{other['id']}", json={"phone": "5125550199"})
    assert r.status_code == 409


def test_soft_delete_hides_customer_and_frees_phone(client, customer):
    assert client.delete(f"/customers/{customer['id']}").status_code == 204
    assert client.get(f"/customers/{customer['id']}").status_code == 404
    assert client.post("/customers", json=VALID_CUSTOMER).status_code == 201


def test_missing_customer_is_404(client):
    assert client.get("/customers/nope").status_code == 404
    assert client.patch("/customers/nope", json={"unit": "1"}).status_code == 404


# ---- jobs ---------------------------------------------------------------------


def _job(client, customer_id, **overrides):
    body = {
        "customer_id": customer_id,
        "issue_category": "no_heat",
        "equipment_type": "furnace",
        "description": "Furnace runs but blows cold air",
        "indoor_temp_f": 62,
        **overrides,
    }
    return client.post("/jobs", json=body)


def test_job_urgency_is_decided_by_server(client, customer):
    r = _job(client, customer["id"])
    assert r.status_code == 201
    job = r.json()
    assert job["urgency"] == "urgent"
    assert job["status"] == "new"
    assert job["triage_reasons"]


def test_client_cannot_set_urgency(client, customer):
    r = _job(client, customer["id"], issue_category="maintenance", urgency="emergency")
    assert r.status_code == 422


def test_gas_smell_job_returns_safety_instructions(client, customer):
    job = _job(client, customer["id"], issue_category="gas_smell", indoor_temp_f=None).json()
    assert job["urgency"] == "emergency"
    assert "Leave the home" in job["safety_instructions"]
    # Still present when the job is fetched later
    fetched = client.get(f"/jobs/{job['id']}").json()
    assert fetched["safety_instructions"] == job["safety_instructions"]


def test_job_for_unknown_customer_is_404(client):
    assert _job(client, "nope").status_code == 404


def test_job_temperature_out_of_range_is_422(client, customer):
    assert _job(client, customer["id"], indoor_temp_f=300).status_code == 422


def test_filter_jobs_by_urgency(client, customer):
    _job(client, customer["id"])
    _job(client, customer["id"], issue_category="co_alarm")
    _job(client, customer["id"], issue_category="maintenance")
    emergencies = client.get("/jobs", params={"urgency": "emergency"}).json()
    assert [j["issue_category"] for j in emergencies] == ["co_alarm"]
    assert len(client.get("/jobs", params={"customer_id": customer["id"]}).json()) == 3


def test_job_status_follows_allowed_transitions(client, customer):
    job_id = _job(client, customer["id"]).json()["id"]
    for step in ["dispatched", "completed"]:
        r = client.patch(f"/jobs/{job_id}/status", json={"status": step})
        assert r.status_code == 200, r.text
        assert r.json()["status"] == step


def test_illegal_status_transition_is_conflict(client, customer):
    job_id = _job(client, customer["id"]).json()["id"]
    r = client.patch(f"/jobs/{job_id}/status", json={"status": "completed"})
    assert r.status_code == 409
    # "scheduled" is only reachable by booking a window, never set by hand
    r = client.patch(f"/jobs/{job_id}/status", json={"status": "scheduled"})
    assert r.status_code == 409
    client.patch(f"/jobs/{job_id}/status", json={"status": "cancelled"})
    r = client.patch(f"/jobs/{job_id}/status", json={"status": "dispatched"})
    assert r.status_code == 409


def test_database_rejects_values_the_api_would_never_send(client, customer, session_factory):
    """Constraints hold even if a future code path skips Pydantic validation."""
    import pytest
    from sqlalchemy.exc import IntegrityError

    from app.models import ServiceJob

    with session_factory() as db:
        bad = ServiceJob(
            customer_id=customer["id"],
            equipment_type="furnace",
            issue_category="no_heat",
            description="x",
            urgency="urgent",
            triage_reasons=[],
            window_start=10,  # window_date missing: half a window
        )
        db.add(bad)
        with pytest.raises(IntegrityError):
            db.commit()
