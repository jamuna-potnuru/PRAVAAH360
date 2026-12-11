"""Tests for Engine 1 (LightGBM), Engine 2 (OR-Tools), Engine 3 15-min sweep, and real 9 KPIs."""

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


def test_engine1_lightgbm_and_engine2_ortools_1000_buses(client: TestClient):
    adm_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {adm_token}"}

    # 1. Run Engine 1 LightGBM demand forecasting
    fc_res = client.post(
        "/api/v1/forecasts/run",
        headers=headers,
        json={"day_of_festival": 6, "auspicious_weight": 2.0, "rain_flag": 0, "train_surge_bonus": 2},
    )
    assert fc_res.status_code == 200
    fc_body = fc_res.json()
    assert fc_body["metrics"]["model_type"] == "LightGBM Regressor"
    assert fc_body["metrics"]["mape_pct"] < 15.0
    assert fc_body["generated_rows"] == 17 * 12  # 17 routes x 12 time slots

    # 2. Run Engine 2 OR-Tools allocation for 1,000 special buses
    alloc_res = client.post(
        "/api/v1/allocations/generate",
        headers=headers,
        json={
            "total_available_buses": 1000,
            "reserve_pct": 15.0,
            "planning_hour": 6,
            "bus_seating_capacity": 50,
            "apply_to_live_fleet": False,
        },
    )
    assert alloc_res.status_code == 200
    alloc = alloc_res.json()
    assert alloc["solver_status"] in ("OPTIMAL", "FEASIBLE")
    assert alloc["reserve_buses"] == 150
    assert alloc["allocated_buses"] + alloc["reserve_buses"] + alloc["unallocated_buses"] == 1000
    assert len(alloc["route_allocations"]) == 17
    assert len(alloc["timetable_slots"]) > 0


def test_engine3_sweep_and_verification(client: TestClient):
    adm_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}
    ).json()["access_token"]
    con_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"}
    ).json()["access_token"]

    # Raise shortage alert -> approve -> run 15-min sweep to verify queue reduction
    al = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con_token}"},
        json={"waiting_passengers": 135},
    ).json()
    rec_id = al["recommendations"][0]["rec_id"]
    client.post(
        f"/api/v1/reallocations/{al['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "APPROVED", "selected_rec_id": rec_id},
    )

    sweep = client.post("/api/v1/reallocations/sweep", headers={"Authorization": f"Bearer {adm_token}"})
    assert sweep.status_code == 200
    assert sweep.json()["verified_dispatches"] >= 1
