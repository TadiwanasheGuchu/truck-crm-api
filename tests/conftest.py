# tests/conftest.py
import os
import tempfile

# must be set before the app (and its cached settings) is imported
os.environ.setdefault("ENABLE_SCHEDULER", "false")
os.environ.setdefault("FILE_STORAGE_DIR", tempfile.mkdtemp(prefix="truckcrm-uploads-"))
# tests drive the dispatch WebSocket with explicit "poll" messages
os.environ.setdefault("WS_PUSH_INTERVAL_SECONDS", "30")
# rate limiting is exercised by dedicated tests that flip it on
os.environ.setdefault("RATE_LIMIT_ENABLED", "false")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base, get_db
from app.main import app
from app.services.notify import DEV_OUTBOX, PUSH_OUTBOX

engine = create_engine(
    "sqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def db_session():
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(db_session):
    def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _clear_dev_outbox():
    DEV_OUTBOX.clear()
    PUSH_OUTBOX.clear()
    yield


def register_company(client, company_name="Acme Trucking", username="admin1",
                     password="password123"):
    """Register a company and return (headers, tokens) for its admin user."""
    r = client.post(
        "/api/v1/auth/register",
        json={"company_name": company_name, "username": username, "password": password},
    )
    assert r.status_code == 201, r.text
    tokens = r.json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}, tokens


@pytest.fixture()
def admin_headers(client):
    headers, _ = register_company(client)
    return headers
