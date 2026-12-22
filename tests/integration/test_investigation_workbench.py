import os
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from database.seeds.synthetic import fixture_id
from trace_bite.config import Settings
from trace_bite.main import create_app
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.persistence.models.runtime import Credential
from trace_bite.security import PASSWORDS, open_database

ORIGIN = {"Origin": "http://testserver"}


@pytest.fixture()
def workbench(tmp_path):
    url = os.getenv("TRACE_BITE_DATABASE_URL")
    if not url:
        pytest.skip("Use an isolated migrated PostgreSQL database.")
    engine = create_engine(url)
    seed(engine)
    password = token_urlsafe(24)
    app = create_app(Settings(url, "development", ORIGIN["Origin"], tmp_path), engine)
    try:
        with engine.connect() as connection, connection.begin() as transaction:
            def database():
                with Session(connection, join_transaction_mode="create_savepoint") as session:
                    yield session

            app.dependency_overrides[open_database] = database
            with Session(connection, join_transaction_mode="create_savepoint") as session, session.begin():
                investigator = session.scalar(select(r.User).where(r.User.handle == "synthetic-investigator"))
                outsider = r.User(id=uuid4(), handle="synthetic-unassigned-test", is_synthetic=True)
                session.add(outsider)
                session.flush()
                session.add(r.UserRole(user_id=outsider.id, role_code="investigator", is_synthetic=True))
                digest = PASSWORDS.hash(password)
                for user in (investigator, outsider):
                    session.merge(Credential(user_id=user.id, password_hash=digest))
            with TestClient(app) as client:
                yield client, connection, password
            transaction.rollback()
    finally:
        engine.dispose()


def sign_in(client, password, actor="synthetic-investigator"):
    response = client.post("/api/v1/auth/session", json={"username": actor, "password": password}, headers=ORIGIN)
    assert response.status_code == 200, response.text
    return {**ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}


def endpoint(number):
    return f"/api/v1/investigations/{fixture_id(i.Investigation, number)}"


def test_scoped_evidence_review_and_duplicate_count_preserve_originals(workbench):
    client, _, password = workbench
    sign_in(client, password, "synthetic-unassigned-test")
    assert client.get(endpoint(0)+"/integration").status_code == 404
    assert client.get("/api/v1/investigations").json()["items"] == []
    headers = sign_in(client, password)
    assert len(client.get("/api/v1/investigations").json()["items"]) == 6
    response = client.get(endpoint(0)+"/integration")
    assert response.status_code == 200, response.text
    before = response.json()
    lab = client.get(endpoint(0)+"/evidence", params={"source":"laboratory","limit":20})
    assert lab.status_code == 200, lab.text
    assert {item["outcome"] for row in lab.json()["items"] for item in row["collections"]} >= {"positive", "negative"}
    assert all(row["fields"] for row in lab.json()["items"])
    outside = fixture_id(e.EvidenceVersion, "C100")
    assert client.get(endpoint(0)+"/evidence", params={"version_id":str(outside)}).status_code == 404
    conflict = next(item for item in before["findings"] if item["code"] == "conflicting_lab_findings")
    result = client.post(endpoint(0)+f"/findings/{conflict['id']}/review",
                         json={"expected_revision":0,"decision":"retain_uncertainty","reason":"Keep both attributed tests."}, headers=headers)
    assert result.status_code == 201, result.text
    pair = {str(fixture_id(e.Case,key)) for key in ("C000","repeat-0")}
    duplicate = next(item for item in before["duplicate_candidates"] if set(item["case_ids"]) == pair)
    result = client.post(endpoint(0)+f"/duplicates/{duplicate['id']}/review", json={
        "expected_revision":duplicate["revision"],"decision":"merge","keep_case_id":str(fixture_id(e.Case,"C000")),
        "reason":"The synthetic fixture documents the repeat report.",
    }, headers=headers)
    assert result.status_code == 201, result.text
    after = client.get(endpoint(0)+"/integration").json()
    assert after["case_count"] == before["case_count"] - 1
    assert after["original_case_count"] == before["original_case_count"]
    assert len(after["evidence"]) == len(before["evidence"])
    assert next(row for row in after["findings"] if row["id"] == conflict["id"])["review"]["decision"] == "retain_uncertainty"
