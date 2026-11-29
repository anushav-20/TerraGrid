"""Test setup: a fresh PostgreSQL database with the real schema, RLS policies and seed data.

Requires a running PostgreSQL. Configure with TEST_PG_ADMIN (default postgres:postgres@localhost:5432).
"""
import os

PG = os.getenv("TEST_PG_ADMIN", "postgres:postgres@localhost:5432")
DB = "terragrid_test"
os.environ["ADMIN_DATABASE_URL"] = f"postgresql+psycopg://{PG}/{DB}"
os.environ["DATABASE_URL"] = f"postgresql+psycopg://terragrid_app:terragrid_app@{PG.split('@')[1]}/{DB}"
os.environ["APP_DB_ROLE"] = "terragrid_app"
os.environ["APP_DB_PASSWORD"] = "terragrid_app"
os.environ["JWT_SECRET"] = "test-secret"
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402

admin = create_engine(f"postgresql+psycopg://{PG}/postgres", isolation_level="AUTOCOMMIT")
with admin.connect() as conn:
    conn.exec_driver_sql(f"DROP DATABASE IF EXISTS {DB} WITH (FORCE)")
    conn.exec_driver_sql(f"CREATE DATABASE {DB}")
admin.dispose()

from app.migrate import migrate  # noqa: E402
from app.seed import DEMO_PASSWORD, seed  # noqa: E402

migrate()
seed()

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    return TestClient(app)


def login(client, email, password=DEMO_PASSWORD):
    resp = client.post("/api/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture(scope="session")
def owner(client):
    return login(client, "owner@terragrid.dev")


@pytest.fixture(scope="session")
def analyst(client):
    return login(client, "analyst@terragrid.dev")


@pytest.fixture(scope="session")
def viewer(client):
    return login(client, "viewer@terragrid.dev")


@pytest.fixture(scope="session")
def other_org(client):
    return login(client, "research@terragrid.dev")
