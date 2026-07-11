# tests/test_dispatch.py
from tests.conftest import register_company
from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck

API = "/api/v1"


def _make_segment(client, headers, trip_id, seq=1, truck_id=None, driver_id=None, **fields):
    payload = {
        "trip_id": trip_id,
        "origin": "Harare",
        "destination": "Bulawayo",
        "sequence_order": seq,
        **fields,
    }
    if truck_id is not None:
        payload["truck_id"] = truck_id
        payload["driver_id"] = driver_id
    r = client.post(f"{API}/trips/segments/", json=payload, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _make_driver_user(client, admin_headers, driver_id, username="drv1"):
    r = client.post(
        f"{API}/users/",
        json={
            "username": username,
            "password": "password123",
            "role": "driver",
            "driver_id": driver_id,
        },
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    r = client.post(
        f"{API}/auth/login", data={"username": username, "password": "password123"}
    )
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _setup(client, headers):
    truck = _make_truck(client, headers)
    driver = _make_driver(client, headers)
    client_rec = _make_client_record(client, headers)
    trip = _make_trip(client, headers, client_rec["id"])
    return truck, driver, client_rec, trip


def _segment_status(client, headers, segment_id, status):
    return client.patch(
        f"{API}/trips/segments/{segment_id}/status",
        json={"status": status},
        headers=headers,
    )


# ---------- reference numbers ----------


def test_reference_numbers_sequential_per_company(client, admin_headers):
    client_rec = _make_client_record(client, admin_headers)
    trip1 = _make_trip(client, admin_headers, client_rec["id"])
    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    assert trip1["reference_number"].startswith("TRP-")
    assert trip1["reference_number"].endswith("-0001")
    assert trip2["reference_number"].endswith("-0002")

    # another company gets its own sequence
    headers_b, _ = register_company(client, "Other Co", "admin_b")
    other_client = _make_client_record(client, headers_b, name="Other Client")
    other_trip = _make_trip(client, headers_b, other_client["id"])
    assert other_trip["reference_number"].endswith("-0001")


# ---------- status lifecycle ----------


def test_illegal_trip_transition_rejected_with_allowed_states(client, admin_headers):
    _, _, _, trip = _setup(client, admin_headers)
    r = client.patch(
        f"{API}/trips/{trip['id']}/status",
        json={"status": "completed"},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "cancelled" in r.json()["detail"]
    assert "in_progress" in r.json()["detail"]

    # terminal states allow nothing
    r = client.patch(
        f"{API}/trips/{trip['id']}/status",
        json={"status": "cancelled"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    r = client.patch(
        f"{API}/trips/{trip['id']}/status",
        json={"status": "in_progress"},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "none" in r.json()["detail"]


def test_illegal_segment_transitions_rejected(client, admin_headers):
    truck, driver, _, trip = _setup(client, admin_headers)
    segment = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    # assigned -> completed skips in_transit
    r = _segment_status(client, admin_headers, segment["id"], "completed")
    assert r.status_code == 409
    assert "in_transit" in r.json()["detail"]

    # pending segment cannot jump straight to in_transit
    pending = _make_segment(client, admin_headers, trip["id"], seq=2)
    r = _segment_status(client, admin_headers, pending["id"], "in_transit")
    assert r.status_code == 409

    # pending -> assigned without a truck/driver is refused
    r = _segment_status(client, admin_headers, pending["id"], "assigned")
    assert r.status_code == 409


def test_trip_status_derived_from_segments(client, admin_headers):
    truck, driver, _, trip = _setup(client, admin_headers)
    seg1 = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    seg2 = _make_segment(client, admin_headers, trip["id"], seq=2)

    # first segment rolling flips the trip to in_progress
    assert _segment_status(client, admin_headers, seg1["id"], "in_transit").status_code == 200
    r = client.get(f"{API}/trips/{trip['id']}", headers=admin_headers)
    assert r.json()["overall_status"] == "in_progress"

    # one completed segment is not enough while another is open
    assert _segment_status(client, admin_headers, seg1["id"], "completed").status_code == 200
    r = client.get(f"{API}/trips/{trip['id']}", headers=admin_headers)
    assert r.json()["overall_status"] == "in_progress"

    # all segments completed -> trip completed
    r = client.post(
        f"{API}/trips/segments/{seg2['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    _segment_status(client, admin_headers, seg2["id"], "in_transit")
    _segment_status(client, admin_headers, seg2["id"], "completed")
    r = client.get(f"{API}/trips/{trip['id']}", headers=admin_headers)
    assert r.json()["overall_status"] == "completed"


def test_manual_completion_requires_finished_segments(client, admin_headers):
    truck, driver, _, trip = _setup(client, admin_headers)
    _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    r = client.patch(
        f"{API}/trips/{trip['id']}/status",
        json={"status": "in_progress"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    r = client.patch(
        f"{API}/trips/{trip['id']}/status",
        json={"status": "completed"},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "not completed" in r.json()["detail"]


# ---------- double booking ----------


WINDOW = {
    "departure_time": "2026-08-01T08:00:00Z",
    "arrival_time": "2026-08-01T18:00:00Z",
}
OVERLAPPING = {
    "departure_time": "2026-08-01T12:00:00Z",
    "arrival_time": "2026-08-01T20:00:00Z",
}
LATER = {
    "departure_time": "2026-08-02T08:00:00Z",
    "arrival_time": "2026-08-02T18:00:00Z",
}


def test_double_booking_same_truck_overlapping_windows(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    _make_segment(
        client, admin_headers, trip["id"],
        truck_id=truck["id"], driver_id=driver["id"], **WINDOW,
    )

    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    other_driver = _make_driver(client, admin_headers, name="Second", license_no="DL-2")
    seg = _make_segment(client, admin_headers, trip2["id"], **OVERLAPPING)
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": other_driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert trip["reference_number"] in r.json()["detail"]

    # a non-overlapping window on the same truck is fine
    seg2 = _make_segment(client, admin_headers, trip2["id"], seq=2, **LATER)
    r = client.post(
        f"{API}/trips/segments/{seg2['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": other_driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text


def test_double_booking_same_driver_and_undated_segments(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    # no dates at all: conservative conflict
    _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    other_truck = _make_truck(client, admin_headers, plate="XYZ789")
    seg = _make_segment(client, admin_headers, trip2["id"])
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": other_truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert trip["reference_number"] in r.json()["detail"]

    # completing the first segment frees the driver
    first = client.get(f"{API}/trips/{trip['id']}/segments/", headers=admin_headers).json()[0]
    _segment_status(client, admin_headers, first["id"], "in_transit")
    _segment_status(client, admin_headers, first["id"], "completed")
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": other_truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text


def test_assignment_eligibility_checks(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    seg = _make_segment(client, admin_headers, trip["id"])

    bad_truck = _make_truck(client, admin_headers, plate="MNT111", status="maintenance")
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": bad_truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "maintenance" in r.json()["detail"]

    r = client.post(
        f"{API}/drivers/", json={"full_name": "Gone", "license_number": "DL-GONE"},
        headers=admin_headers,
    )
    inactive_driver = r.json()
    client.patch(
        f"{API}/drivers/{inactive_driver['id']}", json={"status": "inactive"},
        headers=admin_headers,
    )
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": inactive_driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "inactive" in r.json()["detail"]


# ---------- driver status flips ----------


def test_assignment_flips_driver_status_and_completion_releases(client, admin_headers):
    truck, driver, _, trip = _setup(client, admin_headers)
    seg = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    r = client.get(f"{API}/drivers/{driver['id']}", headers=admin_headers)
    assert r.json()["status"] == "on_trip"

    _segment_status(client, admin_headers, seg["id"], "in_transit")
    _segment_status(client, admin_headers, seg["id"], "completed")
    r = client.get(f"{API}/drivers/{driver['id']}", headers=admin_headers)
    assert r.json()["status"] == "available"


def test_unassign_and_cancellation_release_resources(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    seg = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )

    # unassign puts the segment back to pending and frees the driver
    r = client.post(f"{API}/trips/segments/{seg['id']}/unassign", headers=admin_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "pending"
    assert body["truck_id"] is None and body["driver_id"] is None
    assert (
        client.get(f"{API}/drivers/{driver['id']}", headers=admin_headers).json()["status"]
        == "available"
    )

    # re-assign, then cancelling the trip releases the driver again
    client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    r = client.patch(
        f"{API}/trips/{trip['id']}/status", json={"status": "cancelled"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    assert (
        client.get(f"{API}/drivers/{driver['id']}", headers=admin_headers).json()["status"]
        == "available"
    )


# ---------- events ----------


def test_every_state_change_is_logged_with_who_and_what(client, admin_headers):
    truck, driver, _, trip = _setup(client, admin_headers)
    seg = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    _segment_status(client, admin_headers, seg["id"], "in_transit")

    r = client.post(
        f"{API}/trips/{trip['id']}/check-call",
        json={"note": "Passed Kadoma, all good", "location": "Kadoma"},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.get(f"{API}/trips/{trip['id']}/events", headers=admin_headers)
    assert r.status_code == 200
    events = r.json()
    types = [e["event_type"] for e in events]
    assert "created" in types
    assert "assigned" in types
    assert "status_changed" in types
    assert "check_call" in types
    for event in events:
        assert event["user_id"] is not None
        assert event["created_at"] is not None

    status_events = [e for e in events if e["event_type"] == "status_changed"]
    segment_event = next(e for e in status_events if e["segment_id"] == seg["id"])
    assert segment_event["old_value"] == "assigned"
    assert segment_event["new_value"] == "in_transit"
    # the segment rolling also auto-derived the trip to in_progress
    trip_event = next(e for e in status_events if e["segment_id"] is None)
    assert trip_event["old_value"] == "planned"
    assert trip_event["new_value"] == "in_progress"


# ---------- driver role restrictions ----------


def test_driver_can_only_move_own_segments(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    own = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    other_driver = _make_driver(client, admin_headers, name="Other", license_no="DL-OTH")
    other_truck = _make_truck(client, admin_headers, plate="OTH222")
    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    others = _make_segment(
        client, admin_headers, trip2["id"],
        truck_id=other_truck["id"], driver_id=other_driver["id"], **LATER,
    )

    driver_headers = _make_driver_user(client, admin_headers, driver["id"])

    # own segment: allowed
    r = _segment_status(client, driver_headers, own["id"], "in_transit")
    assert r.status_code == 200, r.text
    # someone else's segment: forbidden
    r = _segment_status(client, driver_headers, others["id"], "in_transit")
    assert r.status_code == 403

    # drivers cannot use dispatcher endpoints
    r = client.post(f"{API}/trips/segments/{others['id']}/unassign", headers=driver_headers)
    assert r.status_code == 403

    # drivers can check-call only on their own trips
    r = client.post(
        f"{API}/trips/{trip['id']}/check-call",
        json={"note": "On the road"},
        headers=driver_headers,
    )
    assert r.status_code == 201
    r = client.post(
        f"{API}/trips/{trip2['id']}/check-call",
        json={"note": "Not my trip"},
        headers=driver_headers,
    )
    assert r.status_code == 403


# ---------- dispatch views ----------


def test_dispatch_board(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    unassigned = _make_segment(client, admin_headers, trip["id"], seq=2)
    trip2 = _make_trip(client, admin_headers, client_rec["id"])

    r = client.get(f"{API}/dispatch/board", headers=admin_headers)
    assert r.status_code == 200
    board = r.json()
    planned_ids = [t["id"] for t in board["planned"]]
    assert trip["id"] in planned_ids and trip2["id"] in planned_ids
    assert board["in_progress"] == []
    assert [s["id"] for s in board["unassigned_segments"]] == [unassigned["id"]]
    # no documents anywhere yet
    missing_ids = [t["id"] for t in board["missing_documents"]]
    assert trip["id"] in missing_ids and trip2["id"] in missing_ids

    # drivers cannot see the board
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="drvb")
    assert client.get(f"{API}/dispatch/board", headers=driver_headers).status_code == 403


def test_available_resources_respects_windows(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    spare_truck = _make_truck(client, admin_headers, plate="SPARE1")
    spare_driver = _make_driver(client, admin_headers, name="Spare", license_no="DL-SP")
    _make_segment(
        client, admin_headers, trip["id"],
        truck_id=truck["id"], driver_id=driver["id"], **WINDOW,
    )

    # overlapping window: busy pair excluded
    r = client.get(
        f"{API}/dispatch/available",
        params={
            "window_start": "2026-08-01T10:00:00Z",
            "window_end": "2026-08-01T14:00:00Z",
        },
        headers=admin_headers,
    )
    body = r.json()
    assert [t["id"] for t in body["trucks"]] == [spare_truck["id"]]
    assert [d["id"] for d in body["drivers"]] == [spare_driver["id"]]

    # a later window frees them
    r = client.get(
        f"{API}/dispatch/available",
        params={
            "window_start": "2026-08-03T08:00:00Z",
            "window_end": "2026-08-03T18:00:00Z",
        },
        headers=admin_headers,
    )
    body = r.json()
    assert {t["id"] for t in body["trucks"]} == {truck["id"], spare_truck["id"]}
    assert {d["id"] for d in body["drivers"]} == {driver["id"], spare_driver["id"]}


def test_schedules_for_driver_and_truck(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    _make_segment(
        client, admin_headers, trip["id"],
        truck_id=truck["id"], driver_id=driver["id"], **WINDOW,
    )
    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    seg2 = _make_segment(client, admin_headers, trip2["id"], **LATER)
    client.post(
        f"{API}/trips/segments/{seg2['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )

    r = client.get(f"{API}/drivers/{driver['id']}/schedule", headers=admin_headers)
    assert r.status_code == 200
    schedule = r.json()
    assert len(schedule) == 2
    assert schedule[0]["trip_reference"] == trip["reference_number"]
    assert schedule[1]["trip_reference"] == trip2["reference_number"]

    r = client.get(f"{API}/trucks/{truck['id']}/schedule", headers=admin_headers)
    assert len(r.json()) == 2

    # a driver may see their own schedule but not someone else's
    other = _make_driver(client, admin_headers, name="Nosy", license_no="DL-NOSY")
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="drvs")
    assert (
        client.get(f"{API}/drivers/{driver['id']}/schedule", headers=driver_headers).status_code
        == 200
    )
    assert (
        client.get(f"{API}/drivers/{other['id']}/schedule", headers=driver_headers).status_code
        == 403
    )


# ---------- quality of life ----------


def test_duplicate_trip_clones_route_unassigned(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    client.patch(
        f"{API}/trips/{trip['id']}",
        json={"cargo_description": "Beverage crates", "rate_amount": "1500.00"},
        headers=admin_headers,
    )
    _make_segment(
        client, admin_headers, trip["id"],
        truck_id=truck["id"], driver_id=driver["id"], distance_km=440.0, **WINDOW,
    )

    r = client.post(f"{API}/trips/{trip['id']}/duplicate", headers=admin_headers)
    assert r.status_code == 201, r.text
    clone = r.json()
    assert clone["id"] != trip["id"]
    assert clone["reference_number"] != trip["reference_number"]
    assert clone["cargo_description"] == "Beverage crates"
    assert clone["overall_status"] == "planned"

    r = client.get(f"{API}/trips/{clone['id']}/segments/", headers=admin_headers)
    segments = r.json()
    assert len(segments) == 1
    cloned = segments[0]
    assert cloned["status"] == "pending"
    assert cloned["truck_id"] is None and cloned["driver_id"] is None
    assert cloned["distance_km"] == 440.0
    assert cloned["departure_time"] is None


def test_trip_filters_by_driver_and_truck(client, admin_headers):
    truck, driver, client_rec, trip = _setup(client, admin_headers)
    _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"]
    )
    other_trip = _make_trip(client, admin_headers, client_rec["id"])

    r = client.get(f"{API}/trips/", params={"driver_id": driver["id"]}, headers=admin_headers)
    assert [t["id"] for t in r.json()["items"]] == [trip["id"]]

    r = client.get(f"{API}/trips/", params={"truck_id": truck["id"] + 999}, headers=admin_headers)
    assert r.json()["total"] == 0

    r = client.get(f"{API}/trips/", params={"status": "planned"}, headers=admin_headers)
    assert {t["id"] for t in r.json()["items"]} == {trip["id"], other_trip["id"]}


def test_fleet_status_endpoint(client, admin_headers):
    truck = _make_truck(client, admin_headers, plate="FLT001")
    client.patch(
        f"{API}/trucks/{truck['id']}", json={"capacity_kg": 20000},
        headers=admin_headers,
    )
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(
        client, admin_headers, trip["id"], truck_id=truck["id"],
        driver_id=driver["id"], distance_km=440.0,
    )
    _segment_status(client, admin_headers, seg["id"], "in_transit")
    r = client.post(
        f"{API}/tracking/pings",
        json={"truck_id": truck["id"],
              "pings": [{"lat": -18.0, "lng": 30.9,
                         "recorded_at": "2026-07-11T08:00:00Z"}]},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.get(f"{API}/dispatch/fleet", headers=admin_headers)
    assert r.status_code == 200, r.text
    item = next(x for x in r.json() if x["plate_number"] == "FLT001")
    assert item["capacity_kg"] == 20000
    assert item["trip"]["trip_reference"] == trip["reference_number"]
    assert item["trip"]["driver_name"] == driver["full_name"]
    assert item["position"]["lat"] == -18.0
    assert item["maintenance_due"] is False

    # drivers cannot see the fleet strip
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="flt1")
    assert client.get(f"{API}/dispatch/fleet", headers=driver_headers).status_code == 403
