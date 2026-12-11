"""Tests for Phase 2 Functional Changes (1-4) and Edge Cases."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.models import Base, Bus
from app.db.seed import seed_milestone1
from app.db.session import get_db
from app.main import create_app


@pytest.fixture()
def ctx():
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
        yield tc, TestingSessionLocal


def test_simplified_occupancy_crowd_level_and_conductor_notification_flow(ctx):
    client, _ = ctx
    con1_token = client.post("/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"}).json()["access_token"]
    adm_token = client.post("/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}).json()["access_token"]

    # Change 2 & 3: Simplified occupancy status + independent waiting estimate & crowd level
    occ_res = client.post(
        "/api/v1/conductor/occupancy",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"occupancy_status": "PARTIALLY_FULL", "waiting_passengers": 100, "crowd_level": "HIGH"},
    )
    assert occ_res.status_code == 200
    assert occ_res.json()["occupancy_status"] == "PARTIALLY_FULL"

    # Submit demand report
    alert_res = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"waiting_passengers": 100, "crowd_level": "HIGH", "occupancy_status": "PARTIALLY_FULL", "notes": "Ghat A rush"},
    )
    assert alert_res.status_code == 201
    alert = alert_res.json()
    assert alert["crowd_level"] == "HIGH"
    assert alert["occupancy_status"] == "PARTIALLY_FULL"
    assert len(alert["recommendations"]) >= 1

    # Admin approves top recommendation -> notifies specific conductor
    rec = alert["recommendations"][0]
    dec_res = client.post(
        f"/api/v1/reallocations/{alert['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "APPROVED", "selected_rec_id": rec["rec_id"]},
    )
    assert dec_res.status_code == 200
    notified_code = dec_res.json()["notified_conductor"]
    notif_id = dec_res.json()["notification_id"]

    # Log in as the notified conductor, acknowledge, then confirm arrival
    target_token = client.post(
        "/api/v1/auth/login", json={"employee_code": notified_code, "password": "pravaah@con"}
    ).json()["access_token"]
    trip = client.get("/api/v1/conductor/trip/current", headers={"Authorization": f"Bearer {target_token}"}).json()
    assert any(n["notification_id"] == notif_id for n in trip["dispatch_notifications"])

    ack = client.post(
        f"/api/v1/conductor/notifications/{notif_id}/acknowledge",
        headers={"Authorization": f"Bearer {target_token}"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "ACKNOWLEDGED"

    arr = client.post(
        f"/api/v1/conductor/notifications/{notif_id}/arrive",
        headers={"Authorization": f"Bearer {target_token}"},
    )
    assert arr.status_code == 200
    assert arr.json()["alert_status"] in ("RESOLVED", "PARTIALLY_RESOLVED")


def test_edge_cases_double_booking_rejection_unavailable_and_no_buses(ctx):
    client, SessionLocal = ctx
    con1_token = client.post("/api/v1/auth/login", json={"employee_code": "CON-001", "password": "pravaah@con"}).json()["access_token"]
    adm_token = client.post("/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}).json()["access_token"]

    # Edge case: Multiple demand reports & double-booking guard
    al1 = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"waiting_passengers": 90, "crowd_level": "HIGH"},
    ).json()
    al2 = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"waiting_passengers": 85, "crowd_level": "MEDIUM"},
    ).json()

    same_bus_id = al1["recommendations"][0]["recommended_bus_id"]
    ok = client.post(
        f"/api/v1/reallocations/{al1['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "APPROVED", "selected_rec_id": al1["recommendations"][0]["rec_id"]},
    )
    assert ok.status_code == 200

    # Attempting to allocate the same bus to alert 2 returns 409 Conflict
    conflict = client.post(
        f"/api/v1/reallocations/{al2['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "MODIFIED", "modified_bus_id": same_bus_id},
    )
    assert conflict.status_code == 409

    # Edge case: Admin rejects recommendation
    rej = client.post(
        f"/api/v1/reallocations/{al2['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "REJECTED", "notes": "Not needed"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "REJECTED"

    # Edge case: Bus becomes unavailable after recommendation generated
    al3 = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"waiting_passengers": 70, "crowd_level": "MEDIUM"},
    ).json()
    rec3_bus = al3["recommendations"][0]["recommended_bus_id"]
    with SessionLocal() as db:
        b = db.get(Bus, rec3_bus)
        b.operational_status = "OUT_OF_SERVICE"
        db.commit()
    unavail = client.post(
        f"/api/v1/reallocations/{al3['alert_id']}/decision",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"decision": "APPROVED", "selected_rec_id": al3["recommendations"][0]["rec_id"]},
    )
    assert unavail.status_code == 409

    # Edge case: All buses on active trips -> 0 recommendations cleanly
    with SessionLocal() as db:
        db.query(Bus).update({Bus.operational_status: "ACTIVE"})
        db.commit()
    al4 = client.post(
        "/api/v1/alerts/shortage",
        headers={"Authorization": f"Bearer {con1_token}"},
        json={"waiting_passengers": 110, "crowd_level": "HIGH"},
    )
    assert al4.status_code == 201
    assert al4.json()["recommendations"] == []


def test_gps_telemetry_ingestion_updates_bus_location(ctx):
    client, _ = ctx
    adm_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {adm_token}"}

    # Verify simulator endpoints are removed
    assert client.get("/api/v1/simulator/status").status_code == 404

    bus_before = client.get("/api/v1/fleet/buses").json()[0]
    gps_res = client.post(
        "/api/v1/telemetry/gps",
        headers=headers,
        json={"bus_id": bus_before["bus_id"], "lat": 17.0199, "lng": 81.7899, "speed_kmph": 31.5},
    )
    assert gps_res.status_code == 200
    bus_after = client.get("/api/v1/fleet/buses").json()[0]
    assert bus_after["current_lat"] == 17.0199
    assert bus_after["current_lng"] == 81.7899
    assert bus_after["speed_kmph"] == 31.5
    assert bus_after["last_gps_at"] is not None


def test_post_bath_destination_aggregation_and_shuttle_dispatch(ctx):
    client, _ = ctx
    locs = client.get("/api/v1/locations").json()
    ghat = next(l for l in locs if l["code"] == "GHAT-PUSHKAR")
    temple = next(l for l in locs if l["code"] == "TMP-KOTILINGESWARA")

    # Pilgrim submits anonymous group request (adds to seeded 18 pax -> 26 >= 25 threshold!)
    req = client.post(
        "/api/v1/pilgrim/post-bath/requests",
        json={"origin_ghat_id": ghat["location_id"], "destination_location_id": temple["location_id"], "group_size": 8},
    )
    assert req.status_code == 201
    assert req.json()["aggregated_pax"] >= 26
    assert req.json()["threshold_reached"] is True
    shuttle_id = req.json()["shuttle_id"]

    adm_token = client.post(
        "/api/v1/auth/login", json={"employee_code": "ADMIN-01", "password": "pravaah@admin"}
    ).json()["access_token"]
    disp = client.post(
        "/api/v1/post-bath/shuttles/dispatch",
        headers={"Authorization": f"Bearer {adm_token}"},
        json={"shuttle_id": shuttle_id},
    )
    assert disp.status_code == 200
    assert disp.json()["status"] == "DISPATCHED"
    notified_code = disp.json()["notified_conductor"]

    # Verify conductor received notification
    con_token = client.post(
        "/api/v1/auth/login", json={"employee_code": notified_code, "password": "pravaah@con"}
    ).json()["access_token"]
    trip = client.get("/api/v1/conductor/trip/current", headers={"Authorization": f"Bearer {con_token}"}).json()
    assert any("Post-Bath Shuttle" in n["destination_name"] for n in trip["dispatch_notifications"])


def test_pilgrim_explore_nearby_places_and_bus_connections(ctx):
    client, _ = ctx
    # 1. Query by GPS coordinates near Pushkar Ghat
    res = client.get("/api/v1/pilgrim/nearby-places?lat=17.0005&lng=81.7725&lang=en")
    assert res.status_code == 200
    body = res.json()
    places = body["places"]
    assert len(places) == 8
    # Sorted by ascending distance
    assert places[0]["distance_km"] <= places[1]["distance_km"]
    # Places with active routes should return real bus ETAs or transfer info
    dow = next(p for p in places if p["code"] == "PLC-DOWLESWARAM")
    assert dow["connection_summary"] in ("DIRECT", "TRANSFER")
    assert len(dow["available_buses"]) >= 1
    assert dow["available_buses"][0]["eta_minutes"] >= 2

    # 2. Manual location selection + Telugu mode
    locs = client.get("/api/v1/locations").json()
    kov = next(l for l in locs if l["code"] == "TERM-KOV")
    res_te = client.get(f"/api/v1/pilgrim/nearby-places?origin_id={kov['location_id']}&lang=te")
    assert res_te.status_code == 200
    assert len(res_te.json()["places"]) == 8


def test_pilgrim_directional_stop_sequencing_transfers_no_service_and_unique_images(ctx):
    client, SessionLocal = ctx
    locs = {l["code"]: l for l in client.get("/api/v1/locations").json()}

    # 1. Direct bus from origin to destination
    d1 = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['TERM-LAL']['location_id']}&dest_id={locs['GHAT-PUSHKAR']['location_id']}"
    ).json()
    assert d1["connection_status"] == "DIRECT"
    assert all(b["is_direct"] for b in d1["available_buses"])
    assert len(d1["available_buses"][0]["intermediate_stops"]) == 4

    # 2. Intermediate stop -> destination in correct order
    d2 = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['ACC-PUSHKARNAGAR']['location_id']}&dest_id={locs['GHAT-PUSHKAR']['location_id']}"
    ).json()
    assert d2["connection_status"] == "DIRECT"
    assert any(b["route_code"] == "T1-LAL-PUSHKAR" for b in d2["available_buses"])

    # 3. Opposite direction must NOT return T1-LAL-PUSHKAR
    d_opp = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['GHAT-PUSHKAR']['location_id']}&dest_id={locs['TERM-LAL']['location_id']}"
    ).json()
    assert not any(b["route_code"] == "T1-LAL-PUSHKAR" for b in d_opp["available_buses"])

    # 4. Valid connecting transfer (TERM-DIW -> GHAT-PUSHKAR via TERM-LAL)
    d_tr = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['TERM-DIW']['location_id']}&dest_id={locs['GHAT-PUSHKAR']['location_id']}"
    ).json()
    assert d_tr["connection_status"] == "TRANSFER"
    assert "Transfer at" in d_tr["available_buses"][0]["transfer_note"]

    # 5. No service available (GHAT-KOVVUR -> GHAT-GOWTHAMI)
    d_none = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['GHAT-KOVVUR']['location_id']}&dest_id={locs['GHAT-GOWTHAMI']['location_id']}"
    ).json()
    assert d_none["connection_status"] == "NO_SERVICE"
    assert d_none["available_buses"] == []
    assert "No direct bus service is currently available" in d_none["status_message"]

    # 6. Missing GPS must return eta_minutes = None (never fake ETA)
    bus_id = d1["available_buses"][0]["bus_id"]
    with SessionLocal() as db:
        b = db.get(Bus, bus_id)
        b.current_lat = None
        b.current_lng = None
        db.commit()
    d_nogps = client.get(
        f"/api/v1/pilgrim/discover?origin_id={locs['TERM-LAL']['location_id']}&dest_id={locs['GHAT-PUSHKAR']['location_id']}"
    ).json()
    match_b = next(x for x in d_nogps["available_buses"] if x["bus_id"] == bus_id)
    assert match_b["has_gps"] is False
    assert match_b["eta_minutes"] is None

    # 7. Nearby places must have zero repeated non-empty images
    places = client.get("/api/v1/pilgrim/nearby-places").json()["places"]
    non_empty_imgs = [p["image_url"] for p in places if p["image_url"]]
    assert len(non_empty_imgs) == len(set(non_empty_imgs))
