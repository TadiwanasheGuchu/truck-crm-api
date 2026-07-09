# tests/test_fleet.py
from datetime import UTC, datetime, timedelta

from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck
from tests.test_dispatch import _make_driver_user, _make_segment, _segment_status

API = "/api/v1"


def _date(days_from_now: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days_from_now)).isoformat()


def _dt(hours_from_now: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours_from_now)).isoformat()


# ---------- compliance documents ----------


def test_expiring_documents_window_and_renewal(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)

    def add_doc(**kwargs):
        r = client.post(f"{API}/compliance/documents", json=kwargs, headers=admin_headers)
        assert r.status_code == 201, r.text
        return r.json()

    add_doc(truck_id=truck["id"], type="insurance", expires_at=_date(10))
    add_doc(driver_id=driver["id"], type="driving_licence", expires_at=_date(400))
    old_permit = add_doc(truck_id=truck["id"], type="permit", expires_at=_date(5))

    r = client.get(f"{API}/compliance/expiring?days=30", headers=admin_headers)
    assert r.status_code == 200
    types = [d["document"]["type"] for d in r.json()]
    assert types == ["permit", "insurance"]  # soonest first; licence far out

    # renewing the permit hides the old copy
    add_doc(truck_id=truck["id"], type="permit", expires_at=_date(200))
    r = client.get(f"{API}/compliance/expiring?days=30", headers=admin_headers)
    types = [d["document"]["type"] for d in r.json()]
    assert types == ["insurance"]
    assert old_permit["id"] not in [d["document"]["id"] for d in r.json()]

    # owner/type mismatches are rejected
    r = client.post(
        f"{API}/compliance/documents",
        json={"truck_id": truck["id"], "type": "driving_licence", "expires_at": _date(30)},
        headers=admin_headers,
    )
    assert r.status_code == 422


def test_expired_licence_blocks_assignment_with_admin_override(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])

    r = client.post(
        f"{API}/compliance/documents",
        json={"driver_id": driver["id"], "type": "driving_licence", "expires_at": _date(-1)},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "driving_licence" in r.json()["detail"]

    # renewal unblocks
    r = client.post(
        f"{API}/compliance/documents",
        json={"driver_id": driver["id"], "type": "driving_licence", "expires_at": _date(365)},
        headers=admin_headers,
    )
    doc = r.json()
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text

    # expired truck insurance blocks too, and admin override is logged
    client.post(f"{API}/trips/segments/{seg['id']}/unassign", headers=admin_headers)
    client.delete(f"{API}/compliance/documents/{doc['id']}", headers=admin_headers)
    client.post(
        f"{API}/compliance/documents",
        json={"driver_id": driver["id"], "type": "driving_licence", "expires_at": _date(-5)},
        headers=admin_headers,
    )
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "override_compliance": True,
        },
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    events = client.get(f"{API}/trips/{trip['id']}/events", headers=admin_headers).json()
    assert "override" in [e["event_type"] for e in events]


def test_override_requires_admin_role(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])

    # create a dispatcher user
    r = client.post(
        f"{API}/users/",
        json={"username": "dispatch1", "password": "password123", "role": "dispatcher"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"{API}/auth/login", data={"username": "dispatch1", "password": "password123"}
    )
    dispatcher_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "override_compliance": True,
        },
        headers=dispatcher_headers,
    )
    assert r.status_code == 403


# ---------- maintenance ----------


def test_maintenance_due_by_odometer_and_date(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 50000},
        headers=admin_headers,
    )

    # km rule: due at 55,000 km
    r = client.post(
        f"{API}/maintenance/schedules",
        json={"truck_id": truck["id"], "description": "Oil change", "interval_km": 5000},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    km_schedule = r.json()
    assert km_schedule["next_due_odometer_km"] == 55000

    # date rule: due yesterday
    r = client.post(
        f"{API}/maintenance/schedules",
        json={
            "truck_id": truck["id"],
            "description": "Annual inspection",
            "interval_days": 365,
            "next_due_date": _date(-1),
        },
        headers=admin_headers,
    )
    date_schedule = r.json()

    # only the date rule is due right now
    r = client.get(f"{API}/maintenance/due", headers=admin_headers)
    due = {d["schedule"]["id"]: d["due_reason"] for d in r.json()}
    assert due == {date_schedule["id"]: "date"}

    # odometer growth makes the km rule due
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 55500},
        headers=admin_headers,
    )
    r = client.get(f"{API}/maintenance/due", headers=admin_headers)
    due = {d["schedule"]["id"]: d["due_reason"] for d in r.json()}
    assert due[km_schedule["id"]] == "odometer"

    # logging the work with schedule_id pushes the next due point forward
    r = client.post(
        f"{API}/maintenance/records",
        json={
            "truck_id": truck["id"],
            "type": "service",
            "description": "Oil change done",
            "odometer_km": 55600,
            "schedule_id": km_schedule["id"],
            "performed_at": _dt(0),
        },
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.get(f"{API}/maintenance/due", headers=admin_headers)
    assert km_schedule["id"] not in {d["schedule"]["id"] for d in r.json()}
    r = client.get(
        f"{API}/maintenance/schedules?truck_id={truck['id']}", headers=admin_headers
    )
    updated = next(s for s in r.json()["items"] if s["id"] == km_schedule["id"])
    assert updated["next_due_odometer_km"] == 60600


def test_odometer_cannot_go_backwards(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 80000},
        headers=admin_headers,
    )
    r = client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 79000},
        headers=admin_headers,
    )
    assert r.status_code == 409

    r = client.post(
        f"{API}/maintenance/records",
        json={
            "truck_id": truck["id"],
            "type": "repair",
            "description": "Brake pads",
            "odometer_km": 70000,
        },
        headers=admin_headers,
    )
    assert r.status_code == 409


def test_trip_completion_advances_odometer(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"current_odometer_km": 10000},
        headers=admin_headers,
    )
    seg = _make_segment(
        client, admin_headers, trip["id"],
        truck_id=truck["id"], driver_id=driver["id"], distance_km=440.0,
    )
    _segment_status(client, admin_headers, seg["id"], "in_transit")
    _segment_status(client, admin_headers, seg["id"], "completed")

    r = client.get(f"{API}/trucks/{truck['id']}", headers=admin_headers)
    assert r.json()["current_odometer_km"] == 10440.0


# ---------- DVIR ----------


def test_dvir_defect_flags_truck_and_opens_maintenance(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)

    r = client.post(
        f"{API}/inspections/",
        json={
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "type": "pre_trip",
            "checklist": {"brakes": "fail", "lights": "ok"},
            "defects_found": True,
            "defects_description": "Brake line leaking",
            "safe_to_operate": False,
        },
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text

    # truck pulled from service
    r = client.get(f"{API}/trucks/{truck['id']}", headers=admin_headers)
    assert r.json()["status"] == "maintenance"

    # open maintenance record created from the defect
    r = client.get(
        f"{API}/maintenance/records?truck_id={truck['id']}&status=open",
        headers=admin_headers,
    )
    records = r.json()["items"]
    assert len(records) == 1
    assert "Brake line leaking" in records[0]["description"]

    # flagged truck cannot be assigned (Phase 4 eligibility)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "maintenance" in r.json()["detail"]


def test_driver_files_own_dvir_only(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    other = _make_driver(client, admin_headers, name="Other", license_no="DL-O2")
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="dvir1")

    payload = {
        "truck_id": truck["id"],
        "driver_id": other["id"],
        "type": "pre_trip",
        "safe_to_operate": True,
    }
    r = client.post(f"{API}/inspections/", json=payload, headers=driver_headers)
    assert r.status_code == 403

    payload["driver_id"] = driver["id"]
    r = client.post(f"{API}/inspections/", json=payload, headers=driver_headers)
    assert r.status_code == 201

    r = client.get(f"{API}/trucks/{truck['id']}/inspections", headers=admin_headers)
    assert r.json()["total"] == 1


# ---------- hours of service ----------


def test_duty_hours_summary_to_the_minute(client, admin_headers):
    driver = _make_driver(client, admin_headers)

    def log(status, start_h, end_h):
        r = client.post(
            f"{API}/duty-logs/",
            json={
                "driver_id": driver["id"],
                "status": status,
                "started_at": _dt(start_h),
                "ended_at": _dt(end_h),
            },
            headers=admin_headers,
        )
        assert r.status_code == 201, r.text

    log("driving", -30, -27.5)   # 2.5 h driving
    log("on_duty", -27.5, -26.25)  # 1.25 h on duty
    log("driving", -5, -3)       # 2 h driving
    log("sleeper", -3, -1)       # 2 h sleeper

    r = client.get(f"{API}/drivers/{driver['id']}/hours?period=week", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["hours"]["driving"] == 4.5
    assert body["hours"]["on_duty"] == 1.25
    assert body["hours"]["sleeper"] == 2.0
    assert body["warnings"] == []

    # day period only sees the recent logs
    r = client.get(f"{API}/drivers/{driver['id']}/hours?period=day", headers=admin_headers)
    assert r.json()["hours"]["driving"] == 2.0

    # invalid log rejected
    r = client.post(
        f"{API}/duty-logs/",
        json={
            "driver_id": driver["id"],
            "status": "driving",
            "started_at": _dt(0),
            "ended_at": _dt(-1),
        },
        headers=admin_headers,
    )
    assert r.status_code == 422


def test_hos_warning_logged_on_assignment_near_limit(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])

    # 10.5h driving in the last day >= 90% of the 11h daily limit
    r = client.post(
        f"{API}/duty-logs/",
        json={
            "driver_id": driver["id"],
            "status": "driving",
            "started_at": _dt(-12),
            "ended_at": _dt(-1.5),
        },
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    events = client.get(f"{API}/trips/{trip['id']}/events", headers=admin_headers).json()
    notes = [e["note"] for e in events if e["event_type"] == "note"]
    assert any(n and "HOS warning" in n for n in notes)


def test_company_hos_thresholds_configurable(client, admin_headers):
    r = client.patch(
        f"{API}/companies/me",
        json={"hos_daily_driving_limit_hours": 9, "hos_weekly_driving_limit_hours": 56},
        headers=admin_headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["hos_daily_driving_limit_hours"] == 9
    assert body["hos_weekly_driving_limit_hours"] == 56


def test_driver_logs_own_hours_only(client, admin_headers):
    driver = _make_driver(client, admin_headers)
    other = _make_driver(client, admin_headers, name="Someone", license_no="DL-S1")
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="hos1")

    r = client.post(
        f"{API}/duty-logs/",
        json={
            "driver_id": other["id"],
            "status": "driving",
            "started_at": _dt(-2),
            "ended_at": _dt(-1),
        },
        headers=driver_headers,
    )
    assert r.status_code == 403

    r = client.get(f"{API}/drivers/{other['id']}/hours", headers=driver_headers)
    assert r.status_code == 403


# ---------- incidents ----------


def test_incident_crud_and_filters(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)

    r = client.post(
        f"{API}/incidents/",
        json={
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "type": "breakdown",
            "severity": "major",
            "occurred_at": _dt(-4),
            "description": "Gearbox failure on the A5",
            "cost_estimate": "1200.00",
        },
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    incident = r.json()

    r = client.get(f"{API}/incidents/?severity=major", headers=admin_headers)
    assert r.json()["total"] == 1
    r = client.get(f"{API}/incidents/?severity=critical", headers=admin_headers)
    assert r.json()["total"] == 0

    r = client.patch(
        f"{API}/incidents/{incident['id']}", json={"severity": "critical"},
        headers=admin_headers,
    )
    assert r.json()["severity"] == "critical"

    assert (
        client.delete(f"{API}/incidents/{incident['id']}", headers=admin_headers).status_code
        == 204
    )
