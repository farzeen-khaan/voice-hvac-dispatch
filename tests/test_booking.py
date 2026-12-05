from app.config import TECHNICIANS
from tests.conftest import VALID_CUSTOMER


def _job(client, customer_id, issue="no_heat", temp=62):
    r = client.post(
        "/jobs",
        json={
            "customer_id": customer_id,
            "issue_category": issue,
            "description": "test job",
            "indoor_temp_f": temp,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_service_area_endpoint(client):
    assert client.get("/service-area/78704").json() == {"zip_code": "78704", "served": True}
    assert client.get("/service-area/78664").json()["served"] is False
    assert client.get("/service-area/abc").status_code == 422


def test_job_outside_service_area_is_rejected(client):
    c = client.post("/customers", json={**VALID_CUSTOMER, "zip_code": "78664"}).json()
    r = client.post(
        "/jobs",
        json={"customer_id": c["id"], "issue_category": "maintenance", "description": "x" * 5},
    )
    assert r.status_code == 422
    assert "service area" in r.json()["detail"]


def test_emergency_is_dispatched_immediately_and_cannot_be_booked(client, customer):
    job = _job(client, customer["id"], issue="gas_smell", temp=None)
    assert job["status"] == "dispatched"
    assert client.get(f"/jobs/{job['id']}/windows").json() == []
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 10})
    assert r.status_code == 409


def test_urgent_job_is_offered_today(client, customer):
    job = _job(client, customer["id"])
    windows = client.get(f"/jobs/{job['id']}/windows").json()
    assert windows[0] == {
        "date": "2026-12-08",
        "start_hour": 10,
        "end_hour": 12,
        "label": "Tuesday December 8, between 10am and 12pm",
    }


def test_booking_schedules_the_job(client, customer):
    job = _job(client, customer["id"])
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "scheduled"
    assert body["window_label"] == "Tuesday December 8, between 10am and 12pm"
    # booking twice is rejected
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 12})
    assert r.status_code == 409


def test_routine_job_cannot_take_a_same_day_window(client, customer):
    job = _job(client, customer["id"], issue="maintenance", temp=None)
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 12})
    assert r.status_code == 422
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-09", "start_hour": 8})
    assert r.status_code == 200


def test_invalid_window_start_is_rejected(client, customer):
    job = _job(client, customer["id"])
    r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 11})
    assert r.status_code == 422


def test_window_fills_at_technician_capacity_and_frees_on_cancel(client, customer):
    booked = []
    for _ in range(TECHNICIANS):
        job = _job(client, customer["id"])
        r = client.post(f"/jobs/{job['id']}/book", json={"date": "2026-12-08", "start_hour": 10})
        assert r.status_code == 200
        booked.append(job["id"])

    extra = _job(client, customer["id"])
    offered = [
        (w["date"], w["start_hour"]) for w in client.get(f"/jobs/{extra['id']}/windows").json()
    ]
    assert ("2026-12-08", 10) not in offered
    r = client.post(f"/jobs/{extra['id']}/book", json={"date": "2026-12-08", "start_hour": 10})
    assert r.status_code == 409
    assert "fully booked" in r.json()["detail"]

    client.patch(f"/jobs/{booked[0]}/status", json={"status": "cancelled"})
    r = client.post(f"/jobs/{extra['id']}/book", json={"date": "2026-12-08", "start_hour": 10})
    assert r.status_code == 200


def test_offered_windows_move_with_the_clock(client, customer, clock):
    job = _job(client, customer["id"])
    from datetime import datetime

    from app.config import TIMEZONE

    clock.now = datetime(2026, 12, 8, 13, 0, tzinfo=TIMEZONE)
    first = client.get(f"/jobs/{job['id']}/windows").json()[0]
    assert (first["date"], first["start_hour"]) == ("2026-12-08", 14)
