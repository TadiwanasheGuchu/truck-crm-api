# tests/test_smoke.py


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_create_and_get_company(client):
    r = client.post("/api/v1/companies/", json={"name": "Acme Trucking"})
    assert r.status_code == 200
    company = r.json()
    assert company["name"] == "Acme Trucking"

    r2 = client.get(f"/api/v1/companies/{company['id']}")
    assert r2.status_code == 200
    assert r2.json()["name"] == "Acme Trucking"


def test_company_not_found_error_shape(client):
    r = client.get("/api/v1/companies/9999")
    assert r.status_code == 404
    body = r.json()
    assert body["detail"] == "Company not found"
    assert body["code"] == 404
