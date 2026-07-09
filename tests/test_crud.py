# tests/test_crud.py
from tests.conftest import register_company


def _make_truck(client, headers, plate="ABC123", **extra):
    r = client.post("/api/v1/trucks/", json={"plate_number": plate, **extra}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _make_driver(client, headers, name="John Moyo", license_no="DL-100"):
    r = client.post(
        "/api/v1/drivers/",
        json={"full_name": name, "license_number": license_no},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _make_client_record(client, headers, name="Delta Beverages"):
    r = client.post("/api/v1/clients/", json={"company_name": name}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def _make_trip(client, headers, client_id):
    r = client.post("/api/v1/trips/", json={"client_id": client_id}, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


# ---------- pagination / filtering / sorting ----------


def test_list_pagination_and_total(client, admin_headers):
    for i in range(5):
        _make_truck(client, admin_headers, plate=f"TRK-{i:03d}")

    r = client.get("/api/v1/trucks/?limit=2&offset=0&sort=plate_number&order=asc",
                   headers=admin_headers)
    assert r.status_code == 200
    page = r.json()
    assert page["total"] == 5
    assert len(page["items"]) == 2
    assert page["items"][0]["plate_number"] == "TRK-000"

    r = client.get("/api/v1/trucks/?limit=2&offset=4", headers=admin_headers)
    assert len(r.json()["items"]) == 1


def test_list_filter_by_status_and_search(client, admin_headers):
    _make_truck(client, admin_headers, plate="AAA111", status="active")
    _make_truck(client, admin_headers, plate="BBB222", status="maintenance")

    r = client.get("/api/v1/trucks/?status=maintenance", headers=admin_headers)
    assert [t["plate_number"] for t in r.json()["items"]] == ["BBB222"]

    r = client.get("/api/v1/trucks/?q=aaa", headers=admin_headers)
    assert [t["plate_number"] for t in r.json()["items"]] == ["AAA111"]


def test_invalid_sort_field_rejected(client, admin_headers):
    r = client.get("/api/v1/trucks/?sort=password", headers=admin_headers)
    assert r.status_code == 422


# ---------- patch ----------


def test_patch_truck_partial_update(client, admin_headers):
    truck = _make_truck(client, admin_headers, plate="OLD111", year=2015)
    r = client.patch(
        f"/api/v1/trucks/{truck['id']}",
        json={"current_odometer_km": 120000.5},
        headers=admin_headers,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["current_odometer_km"] == 120000.5
    assert body["plate_number"] == "OLD111"  # untouched
    assert body["year"] == 2015


def test_patch_rejects_unknown_fields(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    r = client.patch(
        f"/api/v1/trucks/{truck['id']}", json={"nonsense": 1}, headers=admin_headers
    )
    assert r.status_code == 422


def test_patch_validation(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    r = client.patch(
        f"/api/v1/trucks/{truck['id']}", json={"year": 1800}, headers=admin_headers
    )
    assert r.status_code == 422


# ---------- duplicates ----------


def test_duplicate_plate_within_company_conflicts(client, admin_headers):
    _make_truck(client, admin_headers, plate="DUP111")
    r = client.post("/api/v1/trucks/", json={"plate_number": "DUP111"}, headers=admin_headers)
    assert r.status_code == 409

    # same plate in another company is fine
    headers_b, _ = register_company(client, "Other Co", "admin_other")
    r = client.post("/api/v1/trucks/", json={"plate_number": "DUP111"}, headers=headers_b)
    assert r.status_code == 201


def test_duplicate_driver_license_conflicts(client, admin_headers):
    _make_driver(client, admin_headers, license_no="DL-DUP")
    r = client.post(
        "/api/v1/drivers/",
        json={"full_name": "Other Person", "license_number": "DL-DUP"},
        headers=admin_headers,
    )
    assert r.status_code == 409


# ---------- soft delete ----------


def test_soft_delete_truck(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    r = client.delete(f"/api/v1/trucks/{truck['id']}", headers=admin_headers)
    assert r.status_code == 204

    assert client.get(f"/api/v1/trucks/{truck['id']}", headers=admin_headers).status_code == 404
    assert client.get("/api/v1/trucks/", headers=admin_headers).json()["total"] == 0


def test_delete_truck_on_active_trip_blocked(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])

    r = client.post(
        "/api/v1/trips/segments/",
        json={
            "trip_id": trip["id"],
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "origin": "Harare",
            "destination": "Bulawayo",
            "sequence_order": 1,
        },
        headers=admin_headers,
    )
    assert r.status_code == 201

    # truck, driver and client are all blocked while the trip is active
    assert client.delete(f"/api/v1/trucks/{truck['id']}", headers=admin_headers).status_code == 409
    assert (
        client.delete(f"/api/v1/drivers/{driver['id']}", headers=admin_headers).status_code == 409
    )
    assert (
        client.delete(f"/api/v1/clients/{client_rec['id']}", headers=admin_headers).status_code
        == 409
    )

    # completing all segments completes the trip and unblocks deletion
    segment_id = r.json()["id"]
    for status in ("in_transit", "completed"):
        r = client.patch(
            f"/api/v1/trips/segments/{segment_id}/status",
            json={"status": status},
            headers=admin_headers,
        )
        assert r.status_code == 200, r.text
    r = client.get(f"/api/v1/trips/{trip['id']}", headers=admin_headers)
    assert r.json()["overall_status"] == "completed"
    assert client.delete(f"/api/v1/trucks/{truck['id']}", headers=admin_headers).status_code == 204


def test_in_progress_trip_cannot_be_deleted(client, admin_headers):
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    r = client.patch(
        f"/api/v1/trips/{trip['id']}/status", json={"status": "in_progress"},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert client.delete(f"/api/v1/trips/{trip['id']}", headers=admin_headers).status_code == 409


# ---------- segments ----------


def test_segment_lifecycle_crud(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])

    r = client.post(
        "/api/v1/trips/segments/",
        json={
            "trip_id": trip["id"],
            "truck_id": truck["id"],
            "driver_id": driver["id"],
            "origin": "Harare",
            "destination": "Mutare",
            "sequence_order": 1,
        },
        headers=admin_headers,
    )
    segment = r.json()

    # segment created with truck+driver is auto-assigned
    assert segment["status"] == "assigned"

    # patch origin
    r = client.patch(
        f"/api/v1/trips/segments/{segment['id']}", json={"origin": "Gweru"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    assert r.json()["origin"] == "Gweru"

    # assigning a truck from another company is rejected
    headers_b, _ = register_company(client, "Rival Co", "admin_rival")
    r = client.post("/api/v1/trucks/", json={"plate_number": "RIV111"}, headers=headers_b)
    foreign_truck_id = r.json()["id"]
    r = client.post(
        "/api/v1/trips/segments/",
        json={
            "trip_id": trip["id"],
            "origin": "Mutare",
            "destination": "Masvingo",
            "sequence_order": 2,
        },
        headers=admin_headers,
    )
    unassigned = r.json()
    assert unassigned["status"] == "pending"
    r = client.post(
        f"/api/v1/trips/segments/{unassigned['id']}/assign",
        json={"truck_id": foreign_truck_id, "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 404

    # in-transit segment cannot be deleted
    r = client.patch(
        f"/api/v1/trips/segments/{segment['id']}/status", json={"status": "in_transit"},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text
    assert (
        client.delete(f"/api/v1/trips/segments/{segment['id']}", headers=admin_headers).status_code
        == 409
    )


# ---------- cross-tenant on new endpoints ----------


def test_lists_are_company_scoped(client, admin_headers):
    _make_truck(client, admin_headers, plate="MINE01")
    headers_b, _ = register_company(client, "Other Co", "admin_b2")
    _make_truck(client, headers_b, plate="THEIRS")

    plates = [t["plate_number"] for t in
              client.get("/api/v1/trucks/", headers=admin_headers).json()["items"]]
    assert plates == ["MINE01"]


def test_client_email_validation(client, admin_headers):
    r = client.post(
        "/api/v1/clients/",
        json={"company_name": "Bad Email Co", "email": "not-an-email"},
        headers=admin_headers,
    )
    assert r.status_code == 422
