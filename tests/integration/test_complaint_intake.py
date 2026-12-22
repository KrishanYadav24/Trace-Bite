import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from database.seeds.synthetic import day, fixture_id
from trace_bite.config import Settings
from trace_bite.main import create_app
from trace_bite.persistence.models.registry import Branch
from trace_bite.security import open_database

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture()
def intake(tmp_path):
    url = os.getenv("TRACE_BITE_DATABASE_URL")
    if not url:
        pytest.skip("Set TRACE_BITE_DATABASE_URL for complaint integration tests.")
    engine = create_engine(url)
    seed(engine)
    with engine.connect() as connection, connection.begin() as transaction:
        app = create_app(Settings(url, "development", ORIGIN["Origin"], tmp_path), engine)

        def database_override():
            with Session(connection, join_transaction_mode="create_savepoint") as db:
                yield db

        app.dependency_overrides[open_database] = database_override
        with TestClient(app) as client:
            yield client, connection
        transaction.rollback()
    engine.dispose()


def submit(client, data, key=None, *, csrf=None):
    if not csrf:
        csrf = client.post("/api/v1/complaint-intake-sessions", json={}, headers=ORIGIN).json()["csrf_token"]
    return client.post("/api/v1/complaints", json=data,
                       headers={**ORIGIN, "X-CSRF-Token": csrf, "Idempotency-Key": key or str(uuid4())})


def test_denied_location_manual_unknown_and_multiple_exposures(intake):
    client, db = intake
    response = submit(client, {
        "symptoms": ["nausea"], "location_consent": "denied",
        "exposures": [{"food_text": "Snack", "source_type": "unregistered_restaurant",
                       "establishment_text": "Fictional canteen", "exposure_area": "Model Borough"},
                      {"source_type": "home", "food_text": "Soup"}],
    })
    assert response.status_code == 201, response.text
    result = response.json()
    complaint_id = result["complaint_id"]
    assert client.get(f"/api/v1/complaints/{complaint_id}").status_code == 401
    assert client.post("/api/v1/complaint-receipt-sessions", json={
        "complaint_id": complaint_id, "receipt_secret": "x"*64,
    }, headers=ORIGIN).status_code == 404
    redeemed = client.post("/api/v1/complaint-receipt-sessions", json={
        "complaint_id": complaint_id, "receipt_secret": result["receipt_secret"],
    }, headers=ORIGIN)
    assert redeemed.status_code == 200
    saved = client.get(f"/api/v1/complaints/{complaint_id}").json()
    assert len(saved["submitted"]["exposures"]) == 2
    assert saved["submitted"]["exposures"][0]["establishment_text"] == "Fictional canteen"
    assert client.get(f"/api/v1/complaints/{uuid4()}").status_code == 404
    assert db.execute(text("""
        SELECT ce.decision, hint.consent_id FROM consent_events ce
        LEFT JOIN device_location_hints hint ON hint.consent_id = ce.id WHERE ce.complaint_id = :id
    """), {"id": complaint_id}).one() == ("denied", None)


def test_incomplete_intake_is_valid_and_transport_retry_is_idempotent(intake):
    client, _ = intake
    assert submit(client, {"device_hint": {"latitude": 0, "longitude": 0}}).status_code == 422
    csrf = client.post("/api/v1/complaint-intake-sessions", json={}, headers=ORIGIN).json()["csrf_token"]
    key = str(uuid4())
    first = submit(client, {}, key, csrf=csrf)
    assert first.status_code == 201, first.text
    assert submit(client, {}, key, csrf=csrf).json() == first.json()
    assert submit(client, {"others_ill": "no"}, key, csrf=csrf).status_code == 409


def test_overlapping_reports_create_review_candidates(intake):
    client, db = intake
    consumed = day(0).isoformat()
    result = submit(client, {
        "symptoms": ["nausea"], "exposures": [{"source_type": "registered_restaurant",
        "branch_id": str(fixture_id(Branch, 0)), "consumed": {"precision": "instant", "start": consumed}}],
    })
    assert result.status_code == 201, result.text
    assert db.scalar(text("""
        SELECT count(*) FROM duplicate_case_matches dm JOIN complaints c
        ON c.case_id IN (dm.case_a_id, dm.case_b_id) WHERE c.id = :id
    """), {"id": result.json()["complaint_id"]}) > 0
    assert not db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM duplicate_case_decisions dd JOIN duplicate_case_matches dm ON dd.match_id=dm.id
        JOIN complaints c ON c.case_id IN (dm.case_a_id, dm.case_b_id) WHERE c.id=:id)
    """), {"id": result.json()["complaint_id"]})
