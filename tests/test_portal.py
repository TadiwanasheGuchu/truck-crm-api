# tests/test_portal.py
import io
from datetime import UTC, datetime, timedelta

from app.core.security import create_tracking_token
from app.services.notify import DEV_OUTBOX, PUSH_OUTBOX
from tests.test_billing import _completed_trip
from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck
from tests.test_dispatch import _make_driver_user, _make_segment

API = "/api/v1"

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 32


def _make_client_user(client, admin_headers, client_id, username="portal1",
                      email="cu@client.example"):
    r = client.post(
        f"{API}/users/",
        json={
            "username": username,
            "password": "password123",
            "role": "client_user",
            "client_id": client_id,
            "email": email,
        },
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"{API}/auth/login", data={"username": username, "password": "password123"}
    )
    tokens = r.json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


def _date(days: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days)).isoformat()


# ---------- client scoping ----------


def test_client_user_sees_only_their_clients_data(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_a = _make_client_record(client, admin_headers, name="Client A")
    client_b = _make_client_record(client, admin_headers, name="Client B")

    trip_a, _ = _completed_trip(client, admin_headers, client_a["id"], truck, driver)
    trip_b = _make_trip(client, admin_headers, client_b["id"])
    invoice_a = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip_a["id"]]},
        headers=admin_headers,
    ).json()
    client.post(f"{API}/invoices/{invoice_a['id']}/send", headers=admin_headers)

    portal_headers, _ = _make_client_user(client, admin_headers, client_a["id"])

    # shipments: only client A's trips
    r = client.get(f"{API}/portal/shipments", headers=portal_headers)
    assert r.status_code == 200, r.text
    ids = [s["id"] for s in r.json()]
    assert trip_a["id"] in ids and trip_b["id"] not in ids

    # another client's trip is a 404, not a 403 (no existence leak)
    r = client.get(f"{API}/portal/shipments/{trip_b['id']}/tracking", headers=portal_headers)
    assert r.status_code == 404

    # invoices: theirs only, drafts hidden
    r = client.get(f"{API}/portal/invoices", headers=portal_headers)
    numbers = [i["invoice_number"] for i in r.json()]
    assert numbers == [invoice_a["invoice_number"]]
    r = client.get(f"{API}/portal/invoices/{invoice_a['id']}/pdf", headers=portal_headers)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")

    # internal endpoints are completely walled off
    for path in ("/trips/", "/trucks/", "/invoices/", "/notifications/",
                 "/dispatch/board", "/reports/fuel-tax?quarter=2026-Q1"):
        r = client.get(f"{API}{path}", headers=portal_headers)
        assert r.status_code == 403, f"{path} -> {r.status_code}"

    # but auth self-service still works
    assert client.get(f"{API}/auth/me", headers=portal_headers).status_code == 200


# ---------- tracking links ----------


def test_tracking_link_public_expiring_no_leaks(client, admin_headers, db_session):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip, _ = _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver, rate="2500.00",
    )
    portal_headers, _ = _make_client_user(client, admin_headers, client_rec["id"],
                                          username="sharer")

    r = client.get(f"{API}/portal/shipments/{trip['id']}/share", headers=portal_headers)
    assert r.status_code == 200, r.text
    token = r.json()["token"]

    # works logged out
    r = client.get(f"{API}/track/{token}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["reference_number"] == trip["reference_number"]
    labels = [e["label"] for e in body["events"]]
    assert "Shipment booked" in labels and "Delivered" in labels
    # no financials, no user ids, no raw coordinates in the payload
    text = r.text
    assert "2500" not in text and "user_id" not in text and "rate" not in text

    # tampered/garbage tokens die with 410
    assert client.get(f"{API}/track/{token[:-2]}xx").status_code == 410

    # expired-by-time token dies
    stale = create_tracking_token(trip["id"], timedelta(seconds=-30))
    assert client.get(f"{API}/track/{stale}").status_code == 410

    # delivered long ago -> even a fresh token dies
    from app.models.trip import Trip

    db_session.query(Trip).filter(Trip.id == trip["id"]).update(
        {"updated_at": datetime.now(UTC) - timedelta(days=100)}
    )
    db_session.commit()
    fresh = create_tracking_token(trip["id"], timedelta(days=14))
    assert client.get(f"{API}/track/{fresh}").status_code == 410


# ---------- driver end-to-end ----------


def test_driver_flow_end_to_end(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client.patch(
        f"{API}/drivers/{driver['id']}",
        json={"pay_type": "per_km", "pay_rate": "0.50"},
        headers=admin_headers,
    )
    client_rec = _make_client_record(client, admin_headers, name="Contact Co")
    client.patch(
        f"{API}/clients/{client_rec['id']}", json={"phone": "+263771234567"},
        headers=admin_headers,
    )
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"],
        driver_id=driver["id"], distance_km=440.0,
    )
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="road1")

    # 1. see my trip with client contact info
    r = client.get(f"{API}/driver/trips", headers=driver_headers)
    assert r.status_code == 200, r.text
    items = r.json()
    assert len(items) == 1
    assert items[0]["segment_id"] == seg["id"]
    assert items[0]["client_name"] == "Contact Co"
    assert items[0]["client_phone"] == "+263771234567"

    # 2. go in transit with a location stamp
    r = client.post(
        f"{API}/driver/segments/{seg['id']}/status",
        json={"status": "in_transit", "lat": -17.83, "lng": 31.05},
        headers=driver_headers,
    )
    assert r.status_code == 200, r.text

    # 3. upload POD
    r = client.post(
        f"{API}/files/",
        files={"file": ("pod.png", io.BytesIO(PNG), "image/png")},
        headers=driver_headers,
    )
    file_id = r.json()["id"]
    r = client.post(
        f"{API}/driver/segments/{seg['id']}/pod",
        json={"file_id": file_id, "received_by": "M. Sibanda"},
        headers=driver_headers,
    )
    assert r.status_code == 201, r.text

    # 4. complete
    r = client.post(
        f"{API}/driver/segments/{seg['id']}/status",
        json={"status": "completed"},
        headers=driver_headers,
    )
    assert r.status_code == 200

    # 5. expense from the road (forced paid_by_driver)
    r = client.post(
        f"{API}/driver/expenses",
        json={"category": "parking", "amount": "15.00",
              "incurred_at": datetime.now(UTC).isoformat(), "trip_id": trip["id"]},
        headers=driver_headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["paid_by_driver"] is True

    # 6. settlement generated by admin becomes visible to the driver
    r = client.post(
        f"{API}/settlements/generate",
        params={"driver_id": driver["id"], "period_start": _date(-7),
                "period_end": _date(0)},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.get(f"{API}/driver/settlements", headers=driver_headers)
    assert len(r.json()) == 1
    settlement = r.json()[0]
    assert settlement["gross_pay"] == "220.00"          # 440 km @ 0.50
    assert settlement["reimbursements_total"] == "15.00"


def test_push_fires_on_assignment_and_duty_quick_switch(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="push1")

    # register a device, then get assigned
    r = client.post(
        f"{API}/driver/devices",
        json={"token": "fcm-token-abc123", "platform": "android"},
        headers=driver_headers,
    )
    assert r.status_code == 201
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert any(
        p["token"] == "fcm-token-abc123" and "New assignment" in p["title"]
        for p in PUSH_OUTBOX
    )

    # duty quick-switch: open log, then close it by switching
    r = client.get(f"{API}/driver/duty-status", headers=driver_headers)
    assert r.json()["status"] == "off_duty"
    r = client.post(
        f"{API}/driver/duty-status", json={"status": "driving"}, headers=driver_headers
    )
    assert r.json()["status"] == "driving" and r.json()["since"] is not None
    r = client.post(
        f"{API}/driver/duty-status", json={"status": "on_duty"}, headers=driver_headers
    )
    assert r.json()["status"] == "on_duty"
    logs = client.get(f"{API}/driver/duty-logs", headers=driver_headers).json()
    assert len(logs) == 2
    assert logs[0]["ended_at"] is None      # open on_duty log
    assert logs[1]["ended_at"] is not None  # closed driving log

    # open logs count toward HOS hours without blowing up
    r = client.get(f"{API}/drivers/{driver['id']}/hours?period=day", headers=admin_headers)
    assert r.status_code == 200

    # device revocation
    r = client.request(
        "DELETE", f"{API}/driver/devices/fcm-token-abc123", headers=driver_headers
    )
    assert r.status_code == 204


# ---------- quotes ----------


def test_quote_request_to_trip_conversion(client, admin_headers):
    client_rec = _make_client_record(client, admin_headers)
    portal_headers, _ = _make_client_user(
        client, admin_headers, client_rec["id"], username="quoter",
    )

    r = client.post(
        f"{API}/portal/quote-requests",
        json={"origin": "Harare", "destination": "Mutare",
              "cargo_description": "Steel coils", "cargo_weight_kg": 18000,
              "requested_date": _date(3)},
        headers=portal_headers,
    )
    assert r.status_code == 201, r.text
    quote = r.json()
    assert quote["status"] == "pending"

    # staff quotes it; the client user is emailed
    DEV_OUTBOX.clear()
    r = client.patch(
        f"{API}/quotes/{quote['id']}",
        json={"status": "quoted", "quoted_amount": "1800.00"},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert any(m["to"] == "cu@client.example" for m in DEV_OUTBOX)

    r = client.get(f"{API}/portal/quote-requests", headers=portal_headers)
    assert r.json()[0]["status"] == "quoted"
    assert r.json()[0]["quoted_amount"] == "1800.00"

    # conversion pre-fills the trip
    r = client.post(f"{API}/quotes/{quote['id']}/convert", headers=admin_headers)
    assert r.status_code == 200, r.text
    converted = r.json()
    assert converted["status"] == "converted" and converted["trip_id"]

    r = client.get(f"{API}/trips/{converted['trip_id']}", headers=admin_headers)
    trip = r.json()
    assert trip["client_id"] == client_rec["id"]
    assert trip["cargo_description"] == "Steel coils"
    assert trip["rate_amount"] == "1800.00"
    segments = client.get(
        f"{API}/trips/{converted['trip_id']}/segments/", headers=admin_headers
    ).json()
    assert len(segments) == 1
    assert segments[0]["origin"] == "Harare" and segments[0]["status"] == "pending"

    # booked email went out; converting twice is refused
    assert any("booked" in m["subject"].lower() for m in DEV_OUTBOX)
    assert client.post(
        f"{API}/quotes/{quote['id']}/convert", headers=admin_headers
    ).status_code == 409

    # portal shipment list now shows it
    r = client.get(f"{API}/portal/shipments", headers=portal_headers)
    assert converted["trip_id"] in [s["id"] for s in r.json()]


def test_logout_revokes_refresh_token(client, admin_headers):
    r = client.post(
        f"{API}/auth/login", data={"username": "admin1", "password": "password123"}
    )
    refresh_token = r.json()["refresh_token"]

    r = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh_token})
    assert r.status_code == 200

    r = client.post(f"{API}/auth/logout", json={"refresh_token": refresh_token})
    assert r.status_code == 204

    r = client.post(f"{API}/auth/refresh", json={"refresh_token": refresh_token})
    assert r.status_code == 401
    assert "revoked" in r.json()["detail"].lower()
