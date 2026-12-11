"""Milestone 1 backend integration tests covering DB seed, JWT RBAC, GIS nearest lookup, and Pilgrim API."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base
from app.db.seed import seed_milestone1
from app.db.session import get_db
from app.main import create_app


@pytest.fixture()
def client():
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=test_engine)
    with TestingSessionLocal() as db:
        seed_milestone1(db)

    app = create_app()

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as tc:
        yield tc


def test_health_and_seed_counts(client: TestClient):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    locs = client.get("/api/v1/locations").json()
    temp_terminals = [l for l in locs if l["location_type"] == "TEMP_TERMINAL"]
    assert len(temp_terminals) == 10
    assert all(len(t["bays"]) == 4 for t in temp_terminals)

    routes = client.get("/api/v1/routes").json()
    assert len(routes) == 17
    assert {r["tier"] for r in routes} == {1, 2, 3}

    buses = client.get("/api/v1/fleet/buses").json()
    assert len(buses) == 54


def test_jwt_login_and_rbac(client: TestClient):
    login_res = client.post("/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"})
    assert login_res.status_code == 200
    admin_token = login_res.json()["access_token"]

    con_login = client.post("/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"})
    assert con_login.status_code == 200
    con_token = con_login.json()["access_token"]

    # Conductor cannot register a new bus (RBAC 403)
    denied = client.post(
        "/api/v1/fleet/buses",
        headers={"Authorization": f"Bearer {con_token}"},
        json={
            "registration_no": "AP39Z9999",
            "fleet_code": "PRV-999",
            "operator_type": "APSRTC",
            "bus_type": "CITY_SHUTTLE",
            "seating_capacity": 50,
            "crush_capacity": 65,
        },
    )
    assert denied.status_code == 403

    # Admin can register a new bus (201)
    created = client.post(
        "/api/v1/fleet/buses",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "registration_no": "AP39Z9999",
            "fleet_code": "PRV-999",
            "operator_type": "APSRTC",
            "bus_type": "CITY_SHUTTLE",
            "seating_capacity": 50,
            "crush_capacity": 65,
        },
    )
    assert created.status_code == 201
    assert created.json()["fleet_code"] == "PRV-999"


def test_nearest_location_and_bilingual_pilgrim_summary(client: TestClient):
    nearest = client.get("/api/v1/locations/nearest?lat=17.0005&lng=81.7725&location_type=TEMP_TERMINAL&limit=3")
    assert nearest.status_code == 200
    items = nearest.json()
    assert len(items) == 3
    assert items[0]["distance_km"] <= items[1]["distance_km"]

    pilgrim_te = client.get("/api/v1/pilgrim/summary?lang=te")
    assert pilgrim_te.status_code == 200
    body = pilgrim_te.json()
    assert body["is_simulated"] is True
    assert len(body["nearest_terminals"]) == 3
    assert len(body["ghat_crowd"]) == 6
