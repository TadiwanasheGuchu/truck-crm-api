# tests/test_auth.py
from tests.conftest import register_company


def test_register_returns_tokens_and_me_works(client):
    headers, tokens = register_company(client)
    assert tokens["token_type"] == "bearer"

    r = client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 200
    me = r.json()
    assert me["username"] == "admin1"
    assert me["role"] == "admin"
    assert "password_hash" not in me


def test_register_duplicate_username_conflict(client):
    register_company(client)
    r = client.post(
        "/api/v1/auth/register",
        json={"company_name": "Other Co", "username": "admin1", "password": "password123"},
    )
    assert r.status_code == 409


def test_login_and_wrong_password(client):
    register_company(client)

    r = client.post(
        "/api/v1/auth/login", data={"username": "admin1", "password": "password123"}
    )
    assert r.status_code == 200
    assert "access_token" in r.json()

    r = client.post("/api/v1/auth/login", data={"username": "admin1", "password": "wrong"})
    assert r.status_code == 401


def test_refresh_flow(client):
    _, tokens = register_company(client)

    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    new_access = r.json()["access_token"]

    r = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert r.status_code == 200


def test_access_token_rejected_as_refresh(client):
    _, tokens = register_company(client)
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": tokens["access_token"]})
    assert r.status_code == 401


def test_unauthenticated_requests_rejected(client):
    assert client.get("/api/v1/trucks/1").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.post("/api/v1/trucks/", json={"plate_number": "ABC123"}).status_code == 401


def test_driver_role_cannot_manage_resources(client, admin_headers):
    r = client.post(
        "/api/v1/users/",
        json={"username": "driver1", "password": "password123", "role": "driver"},
        headers=admin_headers,
    )
    assert r.status_code == 201

    r = client.post(
        "/api/v1/auth/login", data={"username": "driver1", "password": "password123"}
    )
    driver_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = client.post(
        "/api/v1/trucks/", json={"plate_number": "XYZ789"}, headers=driver_headers
    )
    assert r.status_code == 403

    # non-admin cannot manage users either
    r = client.get("/api/v1/users/", headers=driver_headers)
    assert r.status_code == 403


def test_cross_tenant_isolation(client):
    headers_a, _ = register_company(client, "Company A", "admin_a")
    headers_b, _ = register_company(client, "Company B", "admin_b")

    r = client.post("/api/v1/trucks/", json={"plate_number": "AAA111"}, headers=headers_a)
    assert r.status_code == 201
    truck_id = r.json()["id"]

    # Company A sees its truck; company B gets 404
    assert client.get(f"/api/v1/trucks/{truck_id}", headers=headers_a).status_code == 200
    assert client.get(f"/api/v1/trucks/{truck_id}", headers=headers_b).status_code == 404

    # users list is scoped per company
    r = client.get("/api/v1/users/", headers=headers_a)
    usernames = [u["username"] for u in r.json()]
    assert usernames == ["admin_a"]


def test_change_password(client):
    headers, _ = register_company(client)

    r = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "wrong", "new_password": "newpassword123"},
        headers=headers,
    )
    assert r.status_code == 400

    r = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "password123", "new_password": "newpassword123"},
        headers=headers,
    )
    assert r.status_code == 204

    assert (
        client.post(
            "/api/v1/auth/login", data={"username": "admin1", "password": "password123"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/v1/auth/login", data={"username": "admin1", "password": "newpassword123"}
        ).status_code
        == 200
    )


def test_deactivated_user_locked_out(client, admin_headers):
    r = client.post(
        "/api/v1/users/",
        json={"username": "temp1", "password": "password123", "role": "dispatcher"},
        headers=admin_headers,
    )
    user_id = r.json()["id"]

    r = client.post("/api/v1/auth/login", data={"username": "temp1", "password": "password123"})
    temp_headers = {"Authorization": f"Bearer {r.json()['access_token']}"}

    r = client.patch(f"/api/v1/users/{user_id}", json={"is_active": False}, headers=admin_headers)
    assert r.status_code == 200

    # existing token no longer works, login refused
    assert client.get("/api/v1/auth/me", headers=temp_headers).status_code == 401
    assert (
        client.post(
            "/api/v1/auth/login", data={"username": "temp1", "password": "password123"}
        ).status_code
        == 403
    )


def test_admin_cannot_deactivate_self(client, admin_headers):
    me = client.get("/api/v1/auth/me", headers=admin_headers).json()
    r = client.patch(
        f"/api/v1/users/{me['id']}", json={"is_active": False}, headers=admin_headers
    )
    assert r.status_code == 400
