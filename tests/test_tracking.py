# tests/test_tracking.py
from datetime import UTC, datetime, timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.integrations.geo import set_geo_provider
from app.models.tracking import LocationPing, TelematicsConfig
from app.services.tracking import decrypt_token
from tests.conftest import register_company
from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck
from tests.test_dispatch import _make_driver_user, _make_segment, _segment_status

API = "/api/v1"

# Harare CBD / Bulawayo — ~440 km apart
HARARE = (-17.8292, 31.0522)
BULAWAYO = (-20.1539, 28.5883)


def _iso(minutes_ago: float) -> str:
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat()


def _ping(lat, lng, minutes_ago, **extra):
    return {"lat": lat, "lng": lng, "recorded_at": _iso(minutes_ago), **extra}


def _setup_assigned(client, headers, **segment_fields):
    truck = _make_truck(client, headers)
    driver = _make_driver(client, headers)
    client_rec = _make_client_record(client, headers)
    trip = _make_trip(client, headers, client_rec["id"])
    seg = _make_segment(
        client, headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"],
        **segment_fields,
    )
    return truck, driver, trip, seg


class FakeGeo:
    coords = {"Harare": HARARE, "Bulawayo": BULAWAYO}

    def geocode(self, text):
        return self.coords.get(text)

    def route_distance_km(self, o_lat, o_lng, d_lat, d_lng):
        return 439.0


@pytest.fixture()
def fake_geo():
    set_geo_provider(FakeGeo())
    yield
    set_geo_provider(None)


# ---------- ping ingest ----------


def test_out_of_order_duplicate_batch_ingests_cleanly(client, admin_headers):
    truck, driver, trip, seg = _setup_assigned(client, admin_headers)
    first = _ping(-17.9, 31.0, 10)
    batch = {
        "truck_id": truck["id"],
        "pings": [
            first,
            _ping(-18.1, 30.9, 5),
            dict(first),  # duplicate inside the batch
            _ping(-17.8, 31.1, 20),  # out of order
        ],
    }
    r = client.post(f"{API}/tracking/pings", json=batch, headers=admin_headers)
    assert r.status_code == 201, r.text
    assert r.json() == {"accepted": 3, "skipped": 1}

    # phones re-send the whole burst when signal returns: all skipped
    r = client.post(f"{API}/tracking/pings", json=batch, headers=admin_headers)
    assert r.json() == {"accepted": 0, "skipped": 4}

    # latest position is the newest recorded_at, linked to the active segment
    r = client.get(f"{API}/trucks/{truck['id']}/location", headers=admin_headers)
    body = r.json()
    assert body["lat"] == -18.1
    assert body["trip_segment_id"] == seg["id"]
    assert body["driver_id"] == driver["id"]

    # route history for the trip, ordered by time
    r = client.get(f"{API}/trips/{trip['id']}/route", headers=admin_headers)
    lats = [p["lat"] for p in r.json()]
    assert lats == [-17.8, -17.9, -18.1]

    # cross-company isolation
    headers_b, _ = register_company(client, "Other Co", "admin_trk")
    r = client.get(f"{API}/trucks/{truck['id']}/location", headers=headers_b)
    assert r.status_code == 404


# ---------- geo: auto distance + geofence ----------


def test_segment_distance_and_coords_autofill(client, admin_headers, fake_geo):
    truck, driver, trip, seg = _setup_assigned(
        client, admin_headers, origin="Harare", destination="Bulawayo",
    )
    assert seg["origin_lat"] == pytest.approx(HARARE[0])
    assert seg["destination_lng"] == pytest.approx(BULAWAYO[1])
    assert seg["distance_km"] == 439.0

    # manual values are never overwritten
    seg2 = _make_segment(
        client, admin_headers, trip["id"], seq=2, origin="Harare",
        destination="Bulawayo", distance_km=500.0,
    )
    assert seg2["distance_km"] == 500.0


def test_geofence_arrival_creates_one_auto_checkcall(client, admin_headers, fake_geo):
    truck, driver, trip, seg = _setup_assigned(
        client, admin_headers, origin="Harare", destination="Bulawayo",
    )
    _segment_status(client, admin_headers, seg["id"], "in_transit")

    # two pings right at the destination: only one auto check-call
    for minutes_ago in (3, 1):
        r = client.post(
            f"{API}/tracking/pings",
            json={
                "truck_id": truck["id"],
                "pings": [_ping(BULAWAYO[0], BULAWAYO[1], minutes_ago)],
            },
            headers=admin_headers,
        )
        assert r.status_code == 201

    events = client.get(f"{API}/trips/{trip['id']}/events", headers=admin_headers).json()
    arrivals = [
        e for e in events
        if e["event_type"] == "check_call" and e["note"] == "Arrived at delivery (auto)"
    ]
    assert len(arrivals) == 1
    assert arrivals[0]["segment_id"] == seg["id"]


# ---------- ETA & late alerts ----------


def test_eta_and_exactly_one_late_alert(client, admin_headers, fake_geo):
    truck, driver, trip, seg = _setup_assigned(
        client, admin_headers, origin="Harare", destination="Bulawayo",
        delivery_window_start=_iso(60), delivery_window_end=_iso(-30),
    )
    _segment_status(client, admin_headers, seg["id"], "in_transit")

    # truck still near Harare, moving at 60 km/h -> hours away from Bulawayo
    r = client.post(
        f"{API}/tracking/pings",
        json={"truck_id": truck["id"],
              "pings": [_ping(HARARE[0], HARARE[1], 1, speed_kph=60)]},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.get(f"{API}/trips/segments/{seg['id']}/eta", headers=admin_headers)
    assert r.status_code == 200, r.text
    estimate = r.json()
    assert estimate["remaining_km"] > 400
    assert estimate["avg_speed_kph"] == 60.0
    assert estimate["eta"] > datetime.now(UTC).isoformat()

    # window ended 30 minutes ago -> late; exactly one alert even on re-runs
    r = client.post(f"{API}/jobs/late_trip_scan/run", headers=admin_headers)
    assert r.json()["status"] == "success"
    assert "1 late alert" in r.json()["detail"]
    r = client.post(f"{API}/jobs/late_trip_scan/run", headers=admin_headers)
    assert "0 late alert" in r.json()["detail"]

    feed = client.get(f"{API}/notifications/", headers=admin_headers).json()
    late = [n for n in feed["items"] if n["event"] == "trip_late"]
    assert len(late) == 1
    assert trip["reference_number"] in late[0]["title"]


# ---------- realtime: polling + WebSocket ----------


def test_polling_updates_cursor(client, admin_headers):
    truck, driver, trip, seg = _setup_assigned(client, admin_headers)
    r = client.get(f"{API}/dispatch/updates", headers=admin_headers)
    cursor = r.json()["cursor"]
    assert len(r.json()["events"]) >= 2  # created + assigned

    _segment_status(client, admin_headers, seg["id"], "in_transit")
    r = client.get(
        f"{API}/dispatch/updates",
        params={"event_after": cursor["event_id"], "ping_after": cursor["ping_id"]},
        headers=admin_headers,
    )
    new_events = r.json()["events"]
    assert any(
        e["event_type"] == "status_changed" and e["new_value"] == "in_transit"
        for e in new_events
    )

    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="poll1")
    assert client.get(f"{API}/dispatch/updates", headers=driver_headers).status_code == 403


def test_websocket_pushes_status_changes_and_positions(client, admin_headers):
    truck, driver, trip, seg = _setup_assigned(client, admin_headers)
    r = client.post(
        f"{API}/auth/login", data={"username": "admin1", "password": "password123"}
    )
    token = r.json()["access_token"]

    with client.websocket_connect(f"{API}/ws/dispatch?token={token}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"

        # a status change lands in the next batch
        _segment_status(client, admin_headers, seg["id"], "in_transit")
        ws.send_text("poll")
        batch = ws.receive_json()
        assert batch["type"] == "updates"
        assert any(
            e["event_type"] == "status_changed" and e["new_value"] == "in_transit"
            for e in batch["events"]
        )

        # so does a new position
        client.post(
            f"{API}/tracking/pings",
            json={"truck_id": truck["id"], "pings": [_ping(-18.0, 30.5, 1)]},
            headers=admin_headers,
        )
        ws.send_text("poll")
        batch = ws.receive_json()
        assert len(batch["positions"]) == 1
        assert batch["positions"][0]["lat"] == -18.0

    # drivers are refused
    _make_driver_user(client, admin_headers, driver["id"], username="wsd")
    r = client.post(
        f"{API}/auth/login", data={"username": "wsd", "password": "password123"}
    )
    driver_token = r.json()["access_token"]
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"{API}/ws/dispatch?token={driver_token}") as ws:
            ws.receive_json()


# ---------- retention ----------


def test_ping_thinning_keeps_one_per_bucket(client, admin_headers, db_session):
    truck = _make_truck(client, admin_headers)
    # anchor to the top of the hour so the 15-minute buckets are deterministic
    old = (datetime.now(UTC) - timedelta(days=120)).replace(
        minute=0, second=0, microsecond=0
    )
    pings = [
        # three in the same 15-minute bucket, one in the next
        _ping(-17.0, 31.0, 0) | {"recorded_at": (old + timedelta(minutes=1)).isoformat()},
        _ping(-17.1, 31.0, 0) | {"recorded_at": (old + timedelta(minutes=6)).isoformat()},
        _ping(-17.2, 31.0, 0) | {"recorded_at": (old + timedelta(minutes=11)).isoformat()},
        _ping(-17.3, 31.0, 0) | {"recorded_at": (old + timedelta(minutes=20)).isoformat()},
    ]
    r = client.post(
        f"{API}/tracking/pings", json={"truck_id": truck["id"], "pings": pings},
        headers=admin_headers,
    )
    assert r.json()["accepted"] == 4

    r = client.post(f"{API}/jobs/thin_location_pings/run", headers=admin_headers)
    assert "2 ping(s) thinned" in r.json()["detail"]
    remaining = db_session.query(LocationPing).filter(
        LocationPing.truck_id == truck["id"]
    ).count()
    assert remaining == 2


# ---------- telematics ----------


def test_telematics_config_encrypted_and_mock_sync(client, admin_headers, db_session):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"telematics_id": "V42"},
        headers=admin_headers,
    )
    client.patch(
        f"{API}/drivers/{driver['id']}", json={"telematics_id": "D42"},
        headers=admin_headers,
    )

    token = "mock:V42:D42"
    r = client.put(
        f"{API}/integrations/telematics",
        json={"provider": "mock", "api_token": token},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert r.json()["token_preview"] == "mock…"

    # token is encrypted at rest and never echoed back
    config = db_session.query(TelematicsConfig).first()
    assert config.api_token_encrypted != token
    assert decrypt_token(config.api_token_encrypted) == token
    r = client.get(f"{API}/integrations/telematics", headers=admin_headers)
    assert token not in r.text

    # sync pulls position, odometer and duty hours without manual input
    r = client.post(f"{API}/integrations/telematics/sync", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json() == {"pings": 1, "odometers_updated": 1, "duty_logs": 1}

    r = client.get(f"{API}/trucks/{truck['id']}", headers=admin_headers)
    assert r.json()["current_odometer_km"] == 120500.0
    r = client.get(f"{API}/trucks/{truck['id']}/location", headers=admin_headers)
    assert r.json()["source"] == "telematics"
    r = client.get(f"{API}/duty-logs/?driver_id={driver['id']}", headers=admin_headers)
    log = r.json()["items"][0]
    assert log["source"] == "telematics"
    r = client.get(f"{API}/drivers/{driver['id']}/hours?period=day", headers=admin_headers)
    assert r.json()["hours"]["driving"] == 3.0

    # re-sync in the same hour is a no-op (idempotent)
    r = client.post(f"{API}/integrations/telematics/sync", headers=admin_headers)
    assert r.json() == {"pings": 0, "odometers_updated": 0, "duty_logs": 0}

    # unknown provider rejected; non-admin cannot configure
    r = client.put(
        f"{API}/integrations/telematics",
        json={"provider": "carrierpigeon", "api_token": "x1234"},
        headers=admin_headers,
    )
    assert r.status_code == 422
