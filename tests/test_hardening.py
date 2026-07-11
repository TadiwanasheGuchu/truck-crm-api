# tests/test_hardening.py
from datetime import UTC, datetime, timedelta

from app.core.config import settings
from tests.conftest import register_company
from tests.test_billing import _completed_trip
from tests.test_crud import _make_client_record, _make_driver, _make_truck

API = "/api/v1"


def _dt(hours: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat()


# ---------- analytics ----------


def test_dashboard_reconciles_with_seeded_data(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers, name="Top Client")

    # two completed trips: 1000 (400 km, on-time window) + 500 (100 km)
    _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver,
        rate="1000.00", distance=400.0,
    )
    _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver,
        rate="500.00", distance=100.0,
    )
    r = client.post(
        f"{API}/expenses/",
        json={"category": "fuel", "amount": "200.00", "truck_id": truck["id"],
              "incurred_at": _dt(-1)},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.get(f"{API}/reports/dashboard", headers=admin_headers)
    assert r.status_code == 200, r.text
    kpi = r.json()
    # reconcile against hand-computed numbers
    assert kpi["revenue"] == "1500.00"
    assert kpi["expenses"] == "200.00"
    assert kpi["driver_pay"] == "0.00"
    assert kpi["margin"] == "1300.00"
    assert kpi["distance_km"] == 500.0
    assert kpi["revenue_per_km"] == "3.00"
    assert kpi["cost_per_km"] == "0.40"
    assert kpi["completed_trips"] == 2
    assert kpi["trips_by_status"] == {"completed": 2}
    assert kpi["fleet_utilization_percent"] is not None
    assert kpi["deadhead_km_percent"] is None  # not tracked yet
    assert kpi["receivables_outstanding"] == "0.00"
    assert kpi["top_clients"][0]["client_name"] == "Top Client"
    assert kpi["top_clients"][0]["revenue"] == "1500.00"


def test_entity_reports_and_csv_export(client, admin_headers):
    truck = _make_truck(client, admin_headers, plate="RPT001")
    driver = _make_driver(client, admin_headers, name="Report Driver")
    client_rec = _make_client_record(client, admin_headers, name="CSV Client")
    trip, _ = _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver,
        rate="900.00", distance=300.0,
    )
    # invoice + same-day payment for payment-behaviour numbers
    invoice = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    ).json()
    client.post(f"{API}/invoices/{invoice['id']}/send", headers=admin_headers)
    client.post(
        f"{API}/invoices/{invoice['id']}/payments",
        json={"amount": "900.00", "received_at": _dt(0)},
        headers=admin_headers,
    )

    r = client.get(f"{API}/reports/trucks", headers=admin_headers)
    row = next(x for x in r.json() if x["plate_number"] == "RPT001")
    assert row["segments_completed"] == 1
    assert row["revenue"] == "900.00"

    r = client.get(f"{API}/reports/trucks?format=csv", headers=admin_headers)
    assert r.headers["content-type"].startswith("text/csv")
    assert "plate_number" in r.text and "RPT001" in r.text

    r = client.get(f"{API}/reports/drivers", headers=admin_headers)
    row = next(x for x in r.json() if x["full_name"] == "Report Driver")
    assert row["distance_km"] == 300.0

    r = client.get(f"{API}/reports/clients", headers=admin_headers)
    row = next(x for x in r.json() if x["client_name"] == "CSV Client")
    assert row["trips_completed"] == 1
    assert row["avg_days_to_pay"] == 0.0

    r = client.get(
        f"{API}/reports/fuel-tax?quarter=2026-Q1&format=csv", headers=admin_headers
    )
    assert r.headers["content-type"].startswith("text/csv")


# ---------- audit log ----------


def test_every_mutation_lands_in_audit_log(client, admin_headers):
    truck = _make_truck(client, admin_headers, plate="AUD001")
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 1234.0},
        headers=admin_headers,
    )
    client.delete(f"{API}/trucks/{truck['id']}", headers=admin_headers)

    r = client.get(
        f"{API}/reports/audit-log?entity_type=trucks", headers=admin_headers
    )
    assert r.status_code == 200, r.text
    rows = r.json()["items"]
    actions = [row["action"] for row in rows]
    assert "insert" in actions and "update" in actions

    insert_row = next(row for row in rows if row["action"] == "insert")
    assert insert_row["user_id"] is not None
    assert insert_row["entity_id"] == truck["id"]
    assert insert_row["changes"]["plate_number"] == "AUD001"

    update_row = next(
        row for row in rows
        if row["action"] == "update" and "current_odometer_km" in (row["changes"] or {})
    )
    assert update_row["changes"]["current_odometer_km"] == [None, 1234.0]

    # soft delete shows up as an update to deleted_at
    delete_update = [
        row for row in rows
        if row["action"] == "update" and "deleted_at" in (row["changes"] or {})
    ]
    assert delete_update

    # admins only
    driver = _make_driver(client, admin_headers)
    from tests.test_dispatch import _make_driver_user

    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="aud1")
    assert client.get(f"{API}/reports/audit-log", headers=driver_headers).status_code == 403


def test_passwords_never_reach_the_audit_log(client, admin_headers):
    r = client.get(f"{API}/reports/audit-log?entity_type=users", headers=admin_headers)
    for row in r.json()["items"]:
        assert "password_hash" not in (row["changes"] or {})


# ---------- login lockout & rate limiting ----------


def test_account_lockout_after_repeated_failures(client, admin_headers):
    client.post(
        f"{API}/users/",
        json={"username": "lockme", "password": "password123", "role": "dispatcher"},
        headers=admin_headers,
    )
    for _ in range(5):
        r = client.post(
            f"{API}/auth/login", data={"username": "lockme", "password": "wrong"}
        )
        assert r.status_code == 401

    # locked now — even the correct password is refused with 429
    r = client.post(
        f"{API}/auth/login", data={"username": "lockme", "password": "password123"}
    )
    assert r.status_code == 429
    assert "Retry-After" in r.headers
    assert "locked" in r.json()["detail"].lower()


def test_login_rate_limit(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "LOGIN_RATE_LIMIT_PER_MINUTE", 2)
    register_company(client, "Limit Co", "limit_admin")

    responses = [
        client.post(
            f"{API}/auth/login",
            data={"username": "limit_admin", "password": "password123"},
        ).status_code
        for _ in range(4)
    ]
    assert responses.count(429) >= 1
    assert responses[0] == 200  # the first attempt got through


def test_security_headers_present(client):
    r = client.get("/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
