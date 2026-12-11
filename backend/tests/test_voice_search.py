"""Tests for multilingual Voice-Based Bus Search in the Pilgrim Portal."""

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
        with TestingSessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as c:
        yield c


def test_voice_search_english_matches_discover_api(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={"query": "I am near Kotilingala Ghat. I want to go to Pushkar Ghat.", "lang": "en"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "OK"
    assert data["origin"]["code"] == "GHAT-KOTILINGALA"
    assert data["destination"]["code"] == "GHAT-PUSHKAR"
    assert data["discovery"] is not None

    direct_resp = client.get(
        f"/api/v1/pilgrim/discover?origin_id={data['origin']['location_id']}&dest_id={data['destination']['location_id']}&lang=en"
    )
    assert direct_resp.status_code == 200
    assert data["discovery"] == direct_resp.json()


def test_voice_search_telugu_natural_query(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "నేను కోటిలింగాల ఘాట్ దగ్గర ఉన్నాను. పుష్కర ఘాట్ కి వెళ్లాలి. బస్సులు ఉన్నాయా?",
            "lang": "te",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "OK"
    assert data["origin"]["code"] == "GHAT-KOTILINGALA"
    assert data["destination"]["code"] == "GHAT-PUSHKAR"
    assert data["spoken_summary"]


def test_voice_search_hindi_natural_query(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "मैं कोटिलिंगाला घाट के पास हूँ। मुझे पुष्कर घाट जाना है।",
            "lang": "hi",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "OK"
    assert data["origin"]["code"] == "GHAT-KOTILINGALA"
    assert data["destination"]["code"] == "GHAT-PUSHKAR"
    assert data["spoken_summary"]


def test_voice_search_requires_gps_when_not_granted(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "Find buses from my current location to the nearest ghat.",
            "lang": "en",
            "gps_granted": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "NEED_GPS"
    assert data["needs_gps"] is True
    assert data["discovery"] is None


def test_voice_search_gps_granted_resolves_nearest_ghat_and_buses(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "Find buses from my current location to the nearest ghat.",
            "lang": "en",
            "lat": 17.0332,
            "lng": 81.7975,
            "gps_granted": True,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "OK"
    assert data["origin"]["code"] == "TERM-LAL"
    assert data["destination"]["location_type"] == "GHAT"
    assert data["destination"]["code"] == "GHAT-GOWTHAMI"
    assert data["discovery"]["connection_status"] in ("DIRECT", "TRANSFER", "NO_SERVICE")


def test_voice_search_telugu_gps_and_destination(client):
    resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "నా దగ్గరలో ఉన్న బస్సులు ఏవి? నాకు రాజమండ్రి వెళ్లాలి.",
            "lang": "te",
            "gps_granted": False,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "NEED_GPS"
    assert data["destination"]["code"] == "RAIL-RJY"


def test_voice_search_clarify_and_need_origin(client):
    clarify_resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={"query": "hello buses please", "lang": "en"},
    )
    assert clarify_resp.status_code == 200
    assert clarify_resp.json()["status"] == "CLARIFY"

    need_orig = client.post(
        "/api/v1/pilgrim/voice-search",
        json={"query": "I want to go to Pushkar Ghat", "lang": "en"},
    )
    assert need_orig.status_code == 200
    assert need_orig.json()["status"] == "NEED_ORIGIN"
    assert need_orig.json()["destination"]["code"] == "GHAT-PUSHKAR"


def test_voice_search_auto_detects_telugu_and_hindi_even_when_ui_lang_is_en(client):
    te_resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "నేను కోటిలింగాల ఘాట్ దగ్గర ఉన్నాను. పుష్కర ఘాట్ కి వెళ్లాలి.",
            "lang": "en",
        },
    )
    assert te_resp.status_code == 200
    assert te_resp.json()["detected_lang"] == "te"
    assert te_resp.json()["origin"]["code"] == "GHAT-KOTILINGALA"
    assert te_resp.json()["destination"]["code"] == "GHAT-PUSHKAR"

    hi_resp = client.post(
        "/api/v1/pilgrim/voice-search",
        json={
            "query": "मैं कोटिलिंगाला घाट के पास हूँ। मुझे पुष्कर घाट जाना है।",
            "lang": "en",
        },
    )
    assert hi_resp.status_code == 200
    assert hi_resp.json()["detected_lang"] == "hi"
    assert hi_resp.json()["origin"]["code"] == "GHAT-KOTILINGALA"
    assert hi_resp.json()["destination"]["code"] == "GHAT-PUSHKAR"
