# tests/test_billing.py
from datetime import UTC, datetime, timedelta

from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck
from tests.test_dispatch import _make_driver_user, _make_segment, _segment_status

API = "/api/v1"


def _dt(hours_from_now: float) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours_from_now)).isoformat()


def _today(days: int = 0) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days)).isoformat()


def _current_quarter() -> str:
    now = datetime.now(UTC)
    return f"{now.year}-Q{(now.month - 1) // 3 + 1}"


def _completed_trip(client, headers, client_id, truck, driver, *, rate="1000.00",
                    rate_type="flat", distance=440.0, jurisdiction=None, **trip_extra):
    trip = client.post(
        f"{API}/trips/",
        json={"client_id": client_id, "rate_amount": rate, "rate_type": rate_type,
              **trip_extra},
        headers=headers,
    ).json()
    seg = _make_segment(
        client, headers, trip["id"], truck_id=truck["id"], driver_id=driver["id"],
        distance_km=distance, **({"jurisdiction": jurisdiction} if jurisdiction else {}),
    )
    _segment_status(client, headers, seg["id"], "in_transit")
    _segment_status(client, headers, seg["id"], "completed")
    return trip, seg


# ---------- invoicing ----------


def test_invoice_lifecycle(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip, _ = _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver,
        fuel_surcharge="100.00",
    )
    r = client.post(
        f"{API}/trips/{trip['id']}/charges",
        json={"type": "detention", "description": "3h at delivery", "amount": "50.00"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text

    # draft invoice from the completed trip: 1000 + 100 + 50 = 1150, 15% tax
    r = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [trip["id"]], "tax_rate_percent": "15"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    invoice = r.json()
    assert invoice["invoice_number"].startswith("INV-")
    assert invoice["subtotal"] == "1150.00"
    assert invoice["tax_amount"] == "172.50"
    assert invoice["total"] == "1322.50"
    line_sum = sum(float(li["amount"]) for li in invoice["line_items"])
    assert round(line_sum, 2) == 1150.00
    assert invoice["status"] == "draft"

    # the same trip cannot be invoiced twice
    r = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "already invoiced" in r.json()["detail"]

    # payments only after sending
    r = client.post(
        f"{API}/invoices/{invoice['id']}/payments",
        json={"amount": "1000.00", "received_at": _dt(0)},
        headers=admin_headers,
    )
    assert r.status_code == 409

    r = client.post(f"{API}/invoices/{invoice['id']}/send", headers=admin_headers)
    assert r.status_code == 200
    sent = r.json()
    assert sent["status"] == "sent"
    assert sent["due_at"] is not None  # NET 30 default from client terms

    # partial payment -> partially_paid
    r = client.post(
        f"{API}/invoices/{invoice['id']}/payments",
        json={"amount": "1000.00", "received_at": _dt(0), "method": "eft"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "partially_paid"

    # overpayment rejected
    r = client.post(
        f"{API}/invoices/{invoice['id']}/payments",
        json={"amount": "500.00", "received_at": _dt(0)},
        headers=admin_headers,
    )
    assert r.status_code == 409

    # settle the balance -> paid
    r = client.post(
        f"{API}/invoices/{invoice['id']}/payments",
        json={"amount": "322.50", "received_at": _dt(0)},
        headers=admin_headers,
    )
    assert r.json()["status"] == "paid"


def test_only_completed_trips_invoiceable_and_void_releases(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)

    open_trip = _make_trip(client, admin_headers, client_rec["id"])
    r = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [open_trip["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "completed" in r.json()["detail"]

    trip, _ = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)
    invoice = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    ).json()

    # adding charges to an invoiced trip is blocked
    r = client.post(
        f"{API}/trips/{trip['id']}/charges",
        json={"type": "tolls", "amount": "20.00"},
        headers=admin_headers,
    )
    assert r.status_code == 409

    # voiding releases the trip for re-invoicing
    r = client.post(f"{API}/invoices/{invoice['id']}/void", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "void"
    r = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text


def test_aging_and_overdue_and_credit_warning(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    # NET 0 terms: invoice is due the moment it is sent
    client.patch(
        f"{API}/clients/{client_rec['id']}", json={"payment_terms_days": 0},
        headers=admin_headers,
    )
    trip, _ = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)
    invoice = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    ).json()
    client.post(f"{API}/invoices/{invoice['id']}/send", headers=admin_headers)

    # the list refresh flips it to overdue
    r = client.get(f"{API}/invoices/?status=overdue", headers=admin_headers)
    assert [i["id"] for i in r.json()["items"]] == [invoice["id"]]

    r = client.get(f"{API}/invoices/aging", headers=admin_headers)
    report = r.json()
    assert report["total_outstanding"] == "1000.00"
    bucket = next(b for b in report["buckets"] if b["label"] == "0-30")
    assert bucket["invoice_count"] == 1
    assert bucket["outstanding"] == "1000.00"

    # booking a new trip for this client logs a credit warning event
    new_trip = _make_trip(client, admin_headers, client_rec["id"])
    events = client.get(
        f"{API}/trips/{new_trip['id']}/events", headers=admin_headers
    ).json()
    notes = [e["note"] for e in events if e["event_type"] == "note"]
    assert any(n and "Credit warning" in n for n in notes)


def test_client_rates_price_new_trips(client, admin_headers):
    client_rec = _make_client_record(client, admin_headers)
    r = client.post(
        f"{API}/clients/{client_rec['id']}/rates",
        json={"rate_type": "per_km", "rate_amount": "2.50"},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text

    trip = _make_trip(client, admin_headers, client_rec["id"])
    assert trip["rate_amount"] == "2.50"
    assert trip["rate_type"] == "per_km"

    # lane rate beats the default when the first segment matches it
    r = client.post(
        f"{API}/clients/{client_rec['id']}/rates",
        json={"origin": "Harare", "destination": "Mutare",
              "rate_type": "flat", "rate_amount": "900.00"},
        headers=admin_headers,
    )
    assert r.status_code == 201
    trip2 = client.post(
        f"{API}/trips/", json={"client_id": client_rec["id"]}, headers=admin_headers
    ).json()
    # trip2 got the client default; a fresh client shows pure lane matching
    assert trip2["rate_amount"] == "2.50"

    lane_client = _make_client_record(client, admin_headers, name="Lane Only Co")
    client.post(
        f"{API}/clients/{lane_client['id']}/rates",
        json={"origin": "Harare", "destination": "Mutare",
              "rate_type": "flat", "rate_amount": "900.00"},
        headers=admin_headers,
    )
    trip3 = client.post(
        f"{API}/trips/", json={"client_id": lane_client["id"]}, headers=admin_headers
    ).json()
    assert trip3["rate_amount"] is None
    client.post(
        f"{API}/trips/segments/",
        json={"trip_id": trip3["id"], "origin": "Harare", "destination": "Mutare",
              "sequence_order": 1},
        headers=admin_headers,
    )
    r = client.get(f"{API}/trips/{trip3['id']}", headers=admin_headers)
    assert r.json()["rate_amount"] == "900.00"


# ---------- settlements ----------


def test_settlement_per_km_and_idempotency(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client.patch(
        f"{API}/drivers/{driver['id']}",
        json={"pay_type": "per_km", "pay_rate": "0.50"},
        headers=admin_headers,
    )
    client_rec = _make_client_record(client, admin_headers)
    _completed_trip(client, admin_headers, client_rec["id"], truck, driver, distance=440.0)

    params = {
        "driver_id": driver["id"],
        "period_start": _today(-7),
        "period_end": _today(0),
    }
    r = client.post(f"{API}/settlements/generate", params=params, headers=admin_headers)
    assert r.status_code == 201, r.text
    settlement = r.json()
    # 440 km @ 0.50 = 220.00
    assert settlement["gross_pay"] == "220.00"
    assert settlement["net_pay"] == "220.00"
    assert len(settlement["lines"]) == 1
    assert settlement["lines"][0]["trip_segment_id"] is not None

    # idempotent: the same segment is never settled twice
    r = client.post(f"{API}/settlements/generate", params=params, headers=admin_headers)
    assert r.status_code == 409
    assert "Nothing to settle" in r.json()["detail"]

    # deleting the draft frees the segment for a new run
    r = client.delete(f"{API}/settlements/{settlement['id']}", headers=admin_headers)
    assert r.status_code == 204
    r = client.post(f"{API}/settlements/generate", params=params, headers=admin_headers)
    assert r.status_code == 201


def test_settlement_percentage_hourly_fixed_and_deductions(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    params_base = {"period_start": _today(-7), "period_end": _today(0)}

    # percentage of revenue: 25% of (1000 + 150 surcharge) = 287.50
    pct_driver = _make_driver(client, admin_headers, name="Pct", license_no="DL-PCT")
    client.patch(
        f"{API}/drivers/{pct_driver['id']}",
        json={"pay_type": "percentage_of_revenue", "pay_rate": "25.00"},
        headers=admin_headers,
    )
    _completed_trip(
        client, admin_headers, client_rec["id"], truck, pct_driver,
        fuel_surcharge="150.00",
    )
    r = client.post(
        f"{API}/settlements/generate",
        params={"driver_id": pct_driver["id"], **params_base},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["gross_pay"] == "287.50"

    # hourly: 2.5h driving + 1.5h on_duty = 4h @ 15.00 = 60.00
    hr_driver = _make_driver(client, admin_headers, name="Hourly", license_no="DL-HR")
    client.patch(
        f"{API}/drivers/{hr_driver['id']}",
        json={"pay_type": "hourly", "pay_rate": "15.00"},
        headers=admin_headers,
    )
    for status, start, end in (("driving", -30, -27.5), ("on_duty", -27.5, -26)):
        r = client.post(
            f"{API}/duty-logs/",
            json={"driver_id": hr_driver["id"], "status": status,
                  "started_at": _dt(start), "ended_at": _dt(end)},
            headers=admin_headers,
        )
        assert r.status_code == 201
    r = client.post(
        f"{API}/settlements/generate",
        params={"driver_id": hr_driver["id"], **params_base},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    assert r.json()["gross_pay"] == "60.00"

    # fixed + driver-paid expense reimbursement + manual deduction
    fx_driver = _make_driver(client, admin_headers, name="Fixed", license_no="DL-FX")
    client.patch(
        f"{API}/drivers/{fx_driver['id']}",
        json={"pay_type": "fixed", "pay_rate": "800.00"},
        headers=admin_headers,
    )
    r = client.post(
        f"{API}/expenses/",
        json={"category": "parking", "amount": "25.00", "driver_id": fx_driver["id"],
              "incurred_at": _dt(-24), "paid_by_driver": True},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text
    expense = r.json()
    r = client.post(
        f"{API}/settlements/generate",
        params={"driver_id": fx_driver["id"], **params_base},
        headers=admin_headers,
    )
    settlement = r.json()
    assert settlement["gross_pay"] == "800.00"
    assert settlement["reimbursements_total"] == "25.00"
    assert settlement["net_pay"] == "825.00"

    # settled expense is locked
    r = client.patch(
        f"{API}/expenses/{expense['id']}", json={"amount": "99.00"},
        headers=admin_headers,
    )
    assert r.status_code == 409

    # manual deduction (advance) on the draft
    r = client.post(
        f"{API}/settlements/{settlement['id']}/lines",
        json={"type": "deduction", "description": "Cash advance", "amount": "100.00"},
        headers=admin_headers,
    )
    assert r.status_code == 201
    body = r.json()
    assert body["deductions_total"] == "100.00"
    assert body["net_pay"] == "725.00"

    # status flow draft -> approved -> paid, no skipping
    r = client.patch(
        f"{API}/settlements/{settlement['id']}/status", json={"status": "paid"},
        headers=admin_headers,
    )
    assert r.status_code == 409
    r = client.patch(
        f"{API}/settlements/{settlement['id']}/status", json={"status": "approved"},
        headers=admin_headers,
    )
    assert r.status_code == 200
    # approved settlements refuse new lines
    r = client.post(
        f"{API}/settlements/{settlement['id']}/lines",
        json={"description": "Late deduction", "amount": "10.00"},
        headers=admin_headers,
    )
    assert r.status_code == 409


def test_drivers_see_own_settlements_only(client, admin_headers):
    driver = _make_driver(client, admin_headers)
    other = _make_driver(client, admin_headers, name="Other", license_no="DL-OTH2")
    client.patch(
        f"{API}/drivers/{driver['id']}",
        json={"pay_type": "fixed", "pay_rate": "500.00"},
        headers=admin_headers,
    )
    client.patch(
        f"{API}/drivers/{other['id']}",
        json={"pay_type": "fixed", "pay_rate": "600.00"},
        headers=admin_headers,
    )
    params = {"period_start": _today(-7), "period_end": _today(0)}
    mine = client.post(
        f"{API}/settlements/generate", params={"driver_id": driver["id"], **params},
        headers=admin_headers,
    ).json()
    theirs = client.post(
        f"{API}/settlements/generate", params={"driver_id": other["id"], **params},
        headers=admin_headers,
    ).json()

    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="set1")
    r = client.get(f"{API}/settlements/", headers=driver_headers)
    assert [s["id"] for s in r.json()["items"]] == [mine["id"]]
    assert client.get(
        f"{API}/settlements/{theirs['id']}", headers=driver_headers
    ).status_code == 404

    # nothing financial beyond that
    assert client.get(f"{API}/invoices/", headers=driver_headers).status_code == 403
    assert client.get(f"{API}/expenses/", headers=driver_headers).status_code == 403
    assert (
        client.get(
            f"{API}/reports/fuel-tax?quarter=2026-Q1", headers=driver_headers
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"{API}/settlements/generate",
            params={"driver_id": driver["id"], **params},
            headers=driver_headers,
        ).status_code
        == 403
    )


# ---------- fuel & reports ----------


def test_fuel_tax_report_groups_by_jurisdiction(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    quarter = _current_quarter()

    for jurisdiction, litres, amount in (
        ("Zimbabwe", 300.0, "450.00"),
        ("Zimbabwe", 200.0, "300.00"),
        ("Zambia", 150.0, "240.00"),
    ):
        r = client.post(
            f"{API}/fuel-purchases/",
            json={"truck_id": truck["id"], "litres": litres, "amount": amount,
                  "jurisdiction": jurisdiction, "purchased_at": _dt(-24)},
            headers=admin_headers,
        )
        assert r.status_code == 201, r.text

    # completed segments carry the distance per jurisdiction
    _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver,
        distance=440.0, jurisdiction="Zimbabwe",
    )

    r = client.get(f"{API}/reports/fuel-tax?quarter={quarter}", headers=admin_headers)
    assert r.status_code == 200, r.text
    report = r.json()
    by_name = {j["jurisdiction"]: j for j in report["jurisdictions"]}
    assert by_name["Zimbabwe"]["litres"] == 500.0
    assert by_name["Zimbabwe"]["fuel_cost"] == "750.00"
    assert by_name["Zimbabwe"]["distance_km"] == 440.0
    assert by_name["Zambia"]["litres"] == 150.0
    assert report["total_litres"] == 650.0

    r = client.get(f"{API}/reports/fuel-tax?quarter=nonsense", headers=admin_headers)
    assert r.status_code == 422


def test_fuel_efficiency_from_odometer_readings(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    for odometer, litres, amount in ((10000, 200.0, "300.00"), (11000, 350.0, "525.00")):
        r = client.post(
            f"{API}/fuel-purchases/",
            json={"truck_id": truck["id"], "litres": litres, "amount": amount,
                  "odometer_km": odometer, "jurisdiction": "Zimbabwe",
                  "purchased_at": _dt(-1)},
            headers=admin_headers,
        )
        assert r.status_code == 201, r.text

    # fill-ups advanced the odometer
    r = client.get(f"{API}/trucks/{truck['id']}", headers=admin_headers)
    assert r.json()["current_odometer_km"] == 11000

    r = client.get(
        f"{API}/reports/fuel-efficiency?truck_id={truck['id']}", headers=admin_headers
    )
    body = r.json()
    assert body["distance_km"] == 1000.0
    assert body["litres"] == 350.0
    assert body["litres_per_100km"] == 35.0
    assert body["cost_per_km"] == "0.53"  # 525 / 1000 rounded


# ---------- profitability ----------


def test_trip_profitability(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client.patch(
        f"{API}/drivers/{driver['id']}",
        json={"pay_type": "per_km", "pay_rate": "0.50"},
        headers=admin_headers,
    )
    client_rec = _make_client_record(client, admin_headers)
    trip, _ = _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver, distance=400.0,
    )
    # fuel expense against the trip
    r = client.post(
        f"{API}/expenses/",
        json={"category": "fuel", "amount": "180.00", "trip_id": trip["id"],
              "truck_id": truck["id"], "incurred_at": _dt(-2)},
        headers=admin_headers,
    )
    assert r.status_code == 201
    # settle the driver so pay is allocated (400 km @ 0.50 = 200)
    client.post(
        f"{API}/settlements/generate",
        params={"driver_id": driver["id"], "period_start": _today(-7),
                "period_end": _today(0)},
        headers=admin_headers,
    )

    r = client.get(f"{API}/trips/{trip['id']}/profitability", headers=admin_headers)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["revenue"] == "1000.00"
    assert p["expenses"] == "180.00"
    assert p["driver_pay"] == "200.00"
    assert p["margin"] == "620.00"
    assert p["margin_percent"] == 62.0
    assert p["revenue_per_km"] == "2.50"
