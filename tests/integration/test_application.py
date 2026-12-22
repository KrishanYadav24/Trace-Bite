import os
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from database.seeds.synthetic import day, fixture_id
from trace_bite.config import Settings
from trace_bite.main import create_app
from trace_bite.persistence.models.registry import Organisation, ProductBatch, User
from trace_bite.persistence.models.runtime import Credential
from trace_bite.security import PASSWORDS

ORIGIN = "http://testserver"


@pytest.fixture()
def application(tmp_path, request):
    url = os.getenv("TRACE_BITE_DATABASE_URL")
    if not url:
        pytest.skip("Set TRACE_BITE_DATABASE_URL to a disposable migrated PostgreSQL database.")
    engine = create_engine(url)
    seed(engine)
    password = token_urlsafe(20)
    username = getattr(request, "param", "syn-hospital-01-representative")
    with Session(engine) as db, db.begin():
        user_id = db.scalar(select(User.id).where(User.handle == username))
        existing = db.get(Credential, user_id)
        original = existing.password_hash if existing else None
        db.merge(Credential(user_id=user_id, password_hash=PASSWORDS.hash(password)))
        other = db.scalar(select(Organisation.id).where(Organisation.code == "SYN-HOSPITAL-02"))
    app = create_app(Settings(url, "development", ORIGIN, tmp_path), engine)
    try:
        with TestClient(app) as client:
            yield client, username, password, other
    finally:
        with Session(engine) as db, db.begin():
            credential = db.get(Credential, user_id)
            if original:
                credential.password_hash = original
            else:
                db.delete(credential)
        engine.dispose()


def test_foundation_health_auth_scope_and_private_upload(application):
    client, username, password, other = application
    assert client.get("/health/live").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get("/openapi.json").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401

    result = client.post("/api/v1/auth/session", json={"username": username, "password": password},
                         headers={"Origin": ORIGIN})
    assert result.status_code == 200, result.text
    me = result.json()
    assert me["roles"] == ["hospital_representative"]
    assert client.get(f"/api/v1/organizations/{other}").status_code == 404
    assert client.get(f"/api/v1/organizations/{me['active_org_id']}").status_code == 200
    headers = {"Origin": ORIGIN, "X-CSRF-Token": me["csrf_token"]}
    assert client.post("/api/v1/uploads", data={"purpose": "laboratory"},
                       files={"file": ("fake.json", b"{}")}, headers=headers).status_code == 403
    result = client.post("/api/v1/uploads", data={"purpose": "hospital"},
                         files={"file": ("fixture.json", b'{"is_synthetic":true}')}, headers=headers)
    assert result.status_code == 201, result.text
    assert result.json()["state"] == "staged"
    assert client.post("/api/v1/auth/logout", json={}, headers={"Origin": ORIGIN}).status_code == 403
    assert client.post("/api/v1/auth/logout", json={}, headers=headers).status_code == 204
    assert client.get("/api/v1/auth/me").status_code == 401


@pytest.mark.parametrize("application", ["syn-supplier-01-representative"], indirect=True)
def test_supplier_batch_trace_and_restaurant_menu(application):
    client, username, password, _ = application
    auth = client.post("/api/v1/auth/session", json={"username": username, "password": password},
                       headers={"Origin": ORIGIN}).json()
    headers = {"Origin": ORIGIN, "X-CSRF-Token": auth["csrf_token"]}
    batch = fixture_id(ProductBatch, 0)
    result = client.get("/api/v1/registry/trace", params={"at": day(2).isoformat(), "batch_id": str(batch)})
    assert result.status_code == 200, result.text
    matches = result.json()["matches"]
    assert len({match["branch_id"] for match in matches}) == 3
    assert all(match["usage_status"] == "unverified" and match["candidate_menu_items"] for match in matches)
    denied = client.post("/api/v1/registry/branches", json={
        "code": "x", "name": "Synthetic", "address": "Fictional Lane", "latitude": 0, "longitude": 0,
    }, headers=headers)
    assert denied.status_code == 403
    response = client.post("/api/v1/registry/csv-import",
                           json={"collection": "batches", "content": f"product_id,label\n{batch},unknown\n"},
                           headers=headers)
    assert response.status_code == 200 and len(response.json()["errors"]) == 1
