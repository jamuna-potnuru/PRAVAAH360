"""End-to-end tests for Admin/RTO, Conductor Shortage -> Engine 3 -> Approval, and Pilgrim Discovery."""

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


def test_conductor_shortage_to_engine3_to_admin_approval(client: TestClient):
    con_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"}
    ).json()["access_token"]
    adm_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}
    ).json()["access_token"]

    # 1. Conductor inspects current trip and updates boarding count
    trip = client.get("/api/v1/conductor/trip/current", headers={"Authorization": f"Bearer {con_token}"})
    assert trip.status_code == 200
    assert trip.json()["fleet_code"] == "PRV-001"

    occ_res = client.post(
        "/api/v1/conductor/occupancy",
        headers={"Authorization": f"Bearer {con_token}"},
        json={"boarded_delta": 15, "alighted_delta": 0, "waiting_passengers": 140},
    )
    assert occ_res.status_code == 200
    assert occ_res.json()["current_passengers"] >= 15

    # 2. Conductor submits shortage alert -> Engine 3 generates recommendations
    alert_res = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con_token}"},
        json={"waiting_passengers": 140},
    )
    assert alert_res.status_code == 201
    alert = alert_res.json()
    assert alert["status"] == "RECOMMENDATION_GENERATED"
    assert len(alert["recommendations"]) >= 1
    assert alert["recommendations"][0]["source_min_lock_passed"] is True

    # 3. Admin approves top recommendation -> bus dispatched
    rec_id = alert["recommendations"][0]["rec_id"]
    dec_res = client.post(
        f"/api/v1/reallocations/{alert['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "APPROVED", "selected_rec_id": rec_id, "notes": "Approved for Pushkar surge"},
    )
    assert dec_res.status_code == 200
    assert dec_res.json()["status"] == "DISPATCHED"

    # 4. Conductor sees dispatch notification
    trip_after = client.get("/api/v1/conductor/trip/current", headers={"Authorization": f"Bearer {con_token}"}).json()
    assert trip_after["submitted_alerts"][0]["status"] == "DISPATCHED"


def test_pilgrim_journey_discovery_and_bus_details(client: TestClient):
    locs = client.get("/api/v1/locations").json()
    lal = next(l for l in locs if l["code"] == "TERM-LAL")
    pushkar = next(l for l in locs if l["code"] == "GHAT-PUSHKAR")

    disc = client.get(f"/api/v1/pilgrim/discover?origin_id={lal['location_id']}&dest_id={pushkar['location_id']}&lang=te")
    assert disc.status_code == 200
    body = disc.json()
    assert len(body["available_buses"]) >= 1
    first_bus = body["available_buses"][0]
    assert first_bus["eta_minutes"] >= 2
    assert "route_geojson" in first_bus

    detail = client.get(f"/api/v1/pilgrim/buses/{first_bus['bus_id']}?lang=en")
    assert detail.status_code == 200
    assert detail.json()["fleet_code"] == first_bus["fleet_code"]


def test_demand_analytics_kpis_and_incidents(client: TestClient):
    con_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"}
    ).json()["access_token"]

    demand = client.get("/api/v1/analytics/demand")
    assert demand.status_code == 200
    assert len(demand.json()["forecast_series"]) == 6
    assert len(demand.json()["route_flow"]) == 17

    kpis = client.get("/api/v1/kpis")
    assert kpis.status_code == 200
    assert "fleet_utilization_pct" in kpis.json()

    inc = client.post(
        "/api/v1/incidents",
        headers={"Authorization": f"Bearer {con_token}"},
        json={"incident_type": "DELAY", "description": "Heavy crowd near Pushkar gate", "severity": "HIGH"},
    )
    assert inc.status_code == 201
