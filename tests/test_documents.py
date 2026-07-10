# tests/test_documents.py
import io
from datetime import UTC, datetime, timedelta

from app.services import jobs
from app.services.notify import DEV_OUTBOX
from tests.conftest import register_company
from tests.test_billing import _completed_trip
from tests.test_crud import _make_client_record, _make_driver, _make_trip, _make_truck
from tests.test_dispatch import _make_driver_user, _make_segment

API = "/api/v1"

PNG_MAGIC = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _upload(client, headers, filename="pod.png", content_type="image/png",
            payload=PNG_MAGIC):
    r = client.post(
        f"{API}/files/",
        files={"file": (filename, io.BytesIO(payload), content_type)},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()


def _date(days: int) -> str:
    return (datetime.now(UTC).date() + timedelta(days=days)).isoformat()


# ---------- files ----------


def test_upload_download_and_company_scoping(client, admin_headers):
    uploaded = _upload(client, admin_headers)
    assert uploaded["content_type"] == "image/png"
    assert uploaded["size"] == len(PNG_MAGIC)

    r = client.get(f"{API}/files/{uploaded['id']}", headers=admin_headers)
    assert r.status_code == 200
    assert r.content == PNG_MAGIC
    assert r.headers["content-type"].startswith("image/png")

    # another company cannot see or fetch it
    headers_b, _ = register_company(client, "Other Co", "admin_files")
    assert client.get(f"{API}/files/{uploaded['id']}", headers=headers_b).status_code == 404
    assert client.get(f"{API}/files/", headers=headers_b).json()["total"] == 0

    # disallowed content type
    r = client.post(
        f"{API}/files/",
        files={"file": ("run.exe", io.BytesIO(b"MZ"), "application/x-msdownload")},
        headers=admin_headers,
    )
    assert r.status_code == 422


# ---------- POD flow ----------


def test_driver_pod_upload_and_invoice_gate(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip, seg = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)

    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="podder")

    # POD needs received_by
    file = _upload(client, driver_headers)
    r = client.post(
        f"{API}/trips/{trip['id']}/documents",
        json={"file_id": file["id"], "type": "pod", "segment_id": seg["id"]},
        headers=driver_headers,
    )
    assert r.status_code == 422

    r = client.post(
        f"{API}/trips/{trip['id']}/documents",
        json={
            "file_id": file["id"],
            "type": "pod",
            "segment_id": seg["id"],
            "received_by": "T. Ndlovu",
        },
        headers=driver_headers,
    )
    assert r.status_code == 201, r.text

    # it appears on the trip, with the file inlined and an event logged
    docs = client.get(f"{API}/trips/{trip['id']}/documents", headers=admin_headers).json()
    assert len(docs) == 1
    assert docs[0]["type"] == "pod"
    assert docs[0]["file"]["filename"] == "pod.png"
    events = client.get(f"{API}/trips/{trip['id']}/events", headers=admin_headers).json()
    assert "document_added" in [e["event_type"] for e in events]

    # drivers cannot attach documents to other people's trips
    other_trip = _make_trip(client, admin_headers, client_rec["id"])
    r = client.post(
        f"{API}/trips/{other_trip['id']}/documents",
        json={"file_id": file["id"], "type": "other"},
        headers=driver_headers,
    )
    assert r.status_code == 403

    # setting off: trip without POD invoices fine
    trip2, _ = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)
    r = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip2["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 201
    client.post(f"{API}/invoices/{r.json()['id']}/void", headers=admin_headers)

    # setting on: same trip is blocked until a POD lands
    r = client.patch(
        f"{API}/companies/me", json={"require_pod_for_invoicing": True},
        headers=admin_headers,
    )
    assert r.status_code == 200 and r.json()["require_pod_for_invoicing"] is True
    r = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip2["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 409
    assert "POD required" in r.json()["detail"]

    pod_file = _upload(client, admin_headers, filename="pod2.jpg", content_type="image/jpeg")
    client.post(
        f"{API}/trips/{trip2['id']}/documents",
        json={"file_id": pod_file["id"], "type": "pod", "received_by": "B. Dube"},
        headers=admin_headers,
    )
    r = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip2["id"]]},
        headers=admin_headers,
    )
    assert r.status_code == 201, r.text


# ---------- PDFs & email ----------


def test_invoice_pdf_and_email_with_attachment(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    client.patch(
        f"{API}/clients/{client_rec['id']}", json={"email": "billing@delta.example"},
        headers=admin_headers,
    )
    trip, _ = _completed_trip(
        client, admin_headers, client_rec["id"], truck, driver, fuel_surcharge="100.00",
    )
    invoice = client.post(
        f"{API}/invoices/from-trips",
        json={"trip_ids": [trip["id"]], "tax_rate_percent": "15"},
        headers=admin_headers,
    ).json()

    r = client.get(f"{API}/invoices/{invoice['id']}/pdf", headers=admin_headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF")

    DEV_OUTBOX.clear()
    r = client.post(f"{API}/invoices/{invoice['id']}/send", headers=admin_headers)
    assert r.status_code == 200
    outgoing = [m for m in DEV_OUTBOX if m["to"] == "billing@delta.example"]
    assert len(outgoing) == 1
    assert f"{invoice['invoice_number']}.pdf" in outgoing[0]["attachments"]
    assert invoice["invoice_number"] in outgoing[0]["subject"]


def test_settlement_and_bol_pdfs(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client.patch(
        f"{API}/drivers/{driver['id']}",
        json={"pay_type": "per_km", "pay_rate": "0.50"},
        headers=admin_headers,
    )
    client_rec = _make_client_record(client, admin_headers)
    trip, _ = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)
    settlement = client.post(
        f"{API}/settlements/generate",
        params={"driver_id": driver["id"], "period_start": _date(-7),
                "period_end": _date(0)},
        headers=admin_headers,
    ).json()

    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="pdfd")
    r = client.get(f"{API}/settlements/{settlement['id']}/pdf", headers=driver_headers)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")

    r = client.get(f"{API}/trips/{trip['id']}/bol.pdf", headers=admin_headers)
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    # drivers cannot pull BOLs
    r = client.get(f"{API}/trips/{trip['id']}/bol.pdf", headers=driver_headers)
    assert r.status_code == 403


# ---------- notifications ----------


def test_notification_feed_read_and_preferences(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    trip = _make_trip(client, admin_headers, client_rec["id"])
    seg = _make_segment(client, admin_headers, trip["id"])

    # the driver's user account must exist before assignment to receive the ping
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="notif1")
    r = client.post(
        f"{API}/trips/segments/{seg['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    assert r.status_code == 200, r.text

    r = client.get(f"{API}/notifications/", headers=driver_headers)
    feed = r.json()
    assert feed["total"] == 1
    note = feed["items"][0]
    assert note["event"] == "trip_assigned"
    assert trip["reference_number"] in note["body"]
    assert note["read_at"] is None

    r = client.post(f"{API}/notifications/{note['id']}/read", headers=driver_headers)
    assert r.json()["read_at"] is not None
    r = client.get(f"{API}/notifications/?unread_only=true", headers=driver_headers)
    assert r.json()["total"] == 0

    # completing the trip notifies dispatch staff (the admin)
    for status in ("in_transit", "completed"):
        client.patch(
            f"{API}/trips/segments/{seg['id']}/status", json={"status": status},
            headers=admin_headers,
        )
    r = client.get(f"{API}/notifications/", headers=admin_headers)
    events = [n["event"] for n in r.json()["items"]]
    assert "trip_completed" in events

    # preference opt-out suppresses the in-app copy
    r = client.put(
        f"{API}/notifications/preferences",
        json={"event": "trip_assigned", "in_app": False, "email": False},
        headers=driver_headers,
    )
    assert r.status_code == 200
    trip2 = _make_trip(client, admin_headers, client_rec["id"])
    seg2 = _make_segment(client, admin_headers, trip2["id"])
    client.post(
        f"{API}/trips/segments/{seg2['id']}/assign",
        json={"truck_id": truck["id"], "driver_id": driver["id"]},
        headers=admin_headers,
    )
    r = client.get(f"{API}/notifications/", headers=driver_headers)
    assert r.json()["total"] == 1  # still just the first one


# ---------- background jobs ----------


def test_expiry_scan_one_notification_per_threshold(client, admin_headers):
    driver = _make_driver(client, admin_headers)
    r = client.post(
        f"{API}/compliance/documents",
        json={"driver_id": driver["id"], "type": "driving_licence",
              "expires_at": _date(10)},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.post(f"{API}/jobs/document_expiry_scan/run", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "success"
    assert "1 notification" in r.json()["detail"]

    feed = client.get(f"{API}/notifications/", headers=admin_headers).json()
    expiring = [n for n in feed["items"] if n["event"] == "document_expiring"]
    assert len(expiring) == 1
    assert "10 day(s)" in expiring[0]["title"]

    # re-running does not spam
    r = client.post(f"{API}/jobs/document_expiry_scan/run", headers=admin_headers)
    assert "0 notification" in r.json()["detail"]

    # runs are logged; unknown jobs 404; non-admins 403
    runs = client.get(f"{API}/jobs/runs", headers=admin_headers).json()
    assert runs["total"] == 2
    assert client.post(f"{API}/jobs/nonsense/run", headers=admin_headers).status_code == 404
    driver_headers = _make_driver_user(client, admin_headers, driver["id"], username="jobd")
    assert client.post(
        f"{API}/jobs/document_expiry_scan/run", headers=driver_headers
    ).status_code == 403


def test_overdue_scan_weekly_cadence_and_failure_logging(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    driver = _make_driver(client, admin_headers)
    client_rec = _make_client_record(client, admin_headers)
    client.patch(
        f"{API}/clients/{client_rec['id']}",
        json={"payment_terms_days": 0, "email": "ap@client.example"},
        headers=admin_headers,
    )
    trip, _ = _completed_trip(client, admin_headers, client_rec["id"], truck, driver)
    invoice = client.post(
        f"{API}/invoices/from-trips", json={"trip_ids": [trip["id"]]},
        headers=admin_headers,
    ).json()
    client.post(f"{API}/invoices/{invoice['id']}/send", headers=admin_headers)

    DEV_OUTBOX.clear()
    r = client.post(f"{API}/jobs/overdue_invoice_scan/run", headers=admin_headers)
    assert r.json()["status"] == "success"
    assert "1 reminder" in r.json()["detail"]
    assert any(m["to"] == "ap@client.example" for m in DEV_OUTBOX)

    # same week bucket -> no second reminder
    r = client.post(f"{API}/jobs/overdue_invoice_scan/run", headers=admin_headers)
    assert "0 reminder" in r.json()["detail"]

    # a crashing job lands in the log as failed
    def boom(db):
        raise RuntimeError("kaboom")

    jobs.JOBS["boom"] = boom
    try:
        r = client.post(f"{API}/jobs/boom/run", headers=admin_headers)
        assert r.json()["status"] == "failed"
        assert "kaboom" in r.json()["error"]
    finally:
        del jobs.JOBS["boom"]


def test_maintenance_due_scan_refires_after_reschedule(client, admin_headers):
    truck = _make_truck(client, admin_headers)
    r = client.post(
        f"{API}/maintenance/schedules",
        json={"truck_id": truck["id"], "description": "Brake check",
              "interval_days": 90, "next_due_date": _date(-1)},
        headers=admin_headers,
    )
    schedule = r.json()

    r = client.post(f"{API}/jobs/maintenance_due_scan/run", headers=admin_headers)
    assert "1 notification" in r.json()["detail"]
    r = client.post(f"{API}/jobs/maintenance_due_scan/run", headers=admin_headers)
    assert "0 notification" in r.json()["detail"]

    # moving the due point re-arms the alert
    client.patch(
        f"{API}/maintenance/schedules/{schedule['id']}",
        json={"next_due_date": _date(-2)},
        headers=admin_headers,
    )
    r = client.post(f"{API}/jobs/maintenance_due_scan/run", headers=admin_headers)
    assert "1 notification" in r.json()["detail"]
