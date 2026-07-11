# tests/test_smoke.py
from tests.conftest import register_company


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"] == "up"


def test_register_and_company_me(client):
    headers, _ = register_company(client, company_name="Acme Trucking")
    r = client.get("/api/v1/companies/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["name"] == "Acme Trucking"


def test_error_shape(client, admin_headers):
    r = client.get("/api/v1/trucks/9999", headers=admin_headers)
    assert r.status_code == 404
    body = r.json()
    assert body["detail"] == "Truck not found"
    assert body["code"] == 404
