import tempfile

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import app, get_db
from backend.db import Base, Desk, DeskStaff, User


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    with tempfile.TemporaryDirectory() as directory:
        engine = create_engine(f"sqlite:///{directory}/test.db", connect_args={"check_same_thread": False})
        Base.metadata.create_all(engine)
        factory = sessionmaker(bind=engine)

        def test_db():
            with factory() as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        try:
            yield TestClient(app), factory
        finally:
            app.dependency_overrides.clear()
            engine.dispose()


def login(client, email):
    code = client.post("/api/auth/email/request-code", json={"email": email}).json()["demo_code"]
    assert client.post("/api/auth/email/verify", json={"email": email, "code": code}).status_code == 200
    return client.get("/api/me").json()


def report(client, typ="found"):
    csrf = client.get("/api/me").json()["csrf_token"]
    return client.post("/api/reports", headers={"X-CSRF-Token": csrf}, json={"type": typ, "item_name": "模拟水杯", "category": "bottle",
                                               "occurred_at": "2026-12-05T14:00:00+08:00",
                                               "location": {"location_precision": "point", "lng": 114.362, "lat": 30.54}}).json()["report_id"]


def test_login_csrf_and_claim_flow(setup):
    client, factory = setup
    finder = login(client, "finder@example.edu")
    found_id = report(client)
    owner = login(client, "owner@example.edu")
    csrf_owner = {"X-CSRF-Token": owner["csrf_token"]}
    denied = client.post(f"/api/found-reports/{found_id}/claims", json={"evidence_text": "刻字"})
    assert denied.status_code == 403
    claim = client.post(f"/api/found-reports/{found_id}/claims", headers=csrf_owner,
                        json={"evidence_text": "刻字"})
    assert claim.status_code == 201, claim.text
    claim_id = claim.json()["claim_id"]
    stranger = login(client, "stranger@example.edu")
    assert client.get(f"/api/claims/{claim_id}").status_code == 403
    finder = login(client, "finder@example.edu")
    csrf_finder = {"X-CSRF-Token": finder["csrf_token"]}
    approved = client.patch(f"/api/claims/{claim_id}", headers=csrf_finder, json={"action": "approve"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
    assert client.patch(f"/api/claims/{claim_id}", headers=csrf_finder,
                        json={"action": "confirm_handed_over"}).status_code == 200
    owner = login(client, "owner@example.edu")
    received = client.patch(f"/api/claims/{claim_id}", headers={"X-CSRF-Token": owner["csrf_token"]},
                            json={"action": "confirm_received"})
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "completed"
    assert client.get("/api/found-reports?category=bottle").json()["total"] == 0
    assert client.patch(f"/api/claims/{claim_id}", headers={"X-CSRF-Token": owner["csrf_token"]},
                        json={"action": "confirm_received"}).status_code == 200


def test_desk_deposit_requires_staff(setup):
    client, factory = setup
    with factory.begin() as db:
        db.add(Desk(name="模拟点", address="模拟地址", lng=114.362, lat=30.54))
    finder = login(client, "finder@example.edu")
    found_id = report(client)
    requested = client.post(f"/api/reports/{found_id}/deposit-request",
                            headers={"X-CSRF-Token": finder["csrf_token"]}, json={"desk_id": 1})
    assert requested.status_code == 200, requested.text
    assert requested.json()["custody_status"] == "pending_deposit"
    assert client.get(f"/api/found-reports/{found_id}").json()["pickup_desk"] is None
    other = login(client, "other@example.edu")
    assert client.post(f"/api/reports/{found_id}/accept-deposit",
                       headers={"X-CSRF-Token": other["csrf_token"]}).status_code == 403
    with factory.begin() as db:
        db.add(DeskStaff(desk_id=1, user_id=other["user_id"]))
    accepted = client.post(f"/api/reports/{found_id}/accept-deposit",
                           headers={"X-CSRF-Token": other["csrf_token"]})
    assert accepted.status_code == 200, accepted.text
    assert client.get(f"/api/found-reports/{found_id}").json()["pickup_desk"]["desk_id"] == 1
