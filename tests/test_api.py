import os
import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import app, get_db
from backend.db import Base
from backend.matching import distance_m


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    with tempfile.TemporaryDirectory() as directory:
        engine = create_engine(f"sqlite:///{directory}/test.db", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)

        def test_db():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        try:
            yield TestClient(app)
        finally:
            app.dependency_overrides.clear()
            engine.dispose()


def create(client, typ, category, lng=None, at="2026-12-05T14:00:00+08:00"):
    location = {"location_precision": "unknown"} if lng is None else {
        "location_precision": "point", "name": "模拟地点", "lng": lng, "lat": 30.54}
    return client.post("/api/reports", json={"type": typ, "item_name": "模拟水杯", "category": category,
                                              "occurred_at": at, "location": location})


def test_registration_and_spatial_ranking(client):
    lib = create(client, "found", "bottle", 114.362, "2026-12-05T14:40:00+08:00").json()["report_id"]
    canteen = create(client, "found", "bottle", 114.366, "2026-12-05T14:30:00+08:00").json()["report_id"]
    create(client, "found", "umbrella", 114.362, "2026-12-05T14:10:00+08:00")
    one = create(client, "lost", "bottle", 114.362).json()["report_id"]
    two = create(client, "lost", "bottle", 114.366).json()["report_id"]
    assert client.get(f"/api/reports/{one}/matches").json()["items"][0]["report_id"] == lib
    assert client.get(f"/api/reports/{two}/matches").json()["items"][0]["report_id"] == canteen


def test_unknown_location_and_no_match(client):
    found = create(client, "found", "electronics", 114.366, "2026-12-05T12:00:00+08:00").json()["report_id"]
    lost = client.post("/api/reports", json={"type": "lost", "item_name": "模拟耳机", "category": "electronics",
                                             "noticed_missing_at": "2026-12-05T13:00:00+08:00",
                                             "location": {"location_precision": "unknown"}}).json()["report_id"]
    result = client.get(f"/api/reports/{lost}/matches").json()
    assert result["items"][0]["report_id"] == found
    assert result["applied_filters"]["found_after"] is None
    assert result["applied_filters"]["lng"] is None
    empty = create(client, "lost", "card", None).json()["report_id"]
    assert client.get(f"/api/reports/{empty}/matches").json()["items"] == []
    assert client.get("/api/reports/999/matches").status_code == 404


def test_validation_and_public_projection(client):
    bad = create(client, "found", "bottle", None)
    assert bad.status_code == 422
    row = create(client, "found", "bottle", 114.362123).json()["report_id"]
    item = client.get(f"/api/found-reports/{row}").json()
    assert item["public_location"]["lng"] == 114.362
    assert "location_note" not in item
    assert client.get("/api/found-reports").status_code == 422


def test_distance():
    assert distance_m(114.362, 30.54, 114.362, 30.54) == 0
    assert 300 < distance_m(114.362, 30.54, 114.366, 30.54) < 400
