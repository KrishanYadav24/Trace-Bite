import os
from pathlib import Path
from secrets import token_urlsafe

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from trace_bite.config import Settings
from trace_bite.main import create_app
from trace_bite.persistence.models.registry import User
from trace_bite.persistence.models.runtime import Credential
from trace_bite.security import PASSWORDS, open_database

ORIGIN = {"Origin": "http://testserver"}
DATASET = Path(__file__).resolve().parents[2] / "synthetic_datasets" / "professional_examples"


def test_uploaded_and_mock_reports_review_preserves_provenance(tmp_path, monkeypatch):
    url = os.getenv("TRACE_BITE_DATABASE_URL")
    if not url:
        pytest.skip("Use an isolated migrated PostgreSQL instance to test professional ingestion.")
    engine = create_engine(url)
    seed(engine)
    app = create_app(Settings(url, "development", ORIGIN["Origin"], tmp_path), engine)
    password = token_urlsafe(24)
    token = token_urlsafe(40)
    monkeypatch.setenv("TRACE_BITE_MOCK_HOSPITAL_TOKEN", token)
    monkeypatch.setenv("TRACE_BITE_MOCK_HOSPITAL_ORG", "SYN-HOSPITAL-01")
    with engine.connect() as db, db.begin() as transaction:
        def test_database():
            with Session(db, join_transaction_mode="create_savepoint") as session:
                yield session

        app.dependency_overrides[open_database] = test_database
        with Session(db, join_transaction_mode="create_savepoint") as session, session.begin():
            handles = ["synthetic-investigator", "syn-hospital-01-representative", "syn-laboratory-01-representative"]
            encoded = PASSWORDS.hash(password)
            for identification in session.scalars(select(User.id).where(User.handle.in_(handles))):
                session.merge(Credential(user_id=identification, password_hash=encoded))
        with TestClient(app) as client:
            def sign_in(handle):
                response = client.post("/api/v1/auth/session", json={"username": handle, "password": password},
                                       headers=ORIGIN)
                assert response.status_code == 200, response.text
                return {**ORIGIN, "X-CSRF-Token": response.json()["csrf_token"]}

            laboratory = sign_in(handles[2])
            staged = client.post("/api/v1/uploads", files={"file": ("sample.csv", (DATASET / "laboratory_summary.csv").read_bytes())},
                                 data={"purpose": "laboratory"}, headers=laboratory)
            assert staged.status_code == 201, staged.text
            data = {"upload_id": staged.json()["id"]}
            first = client.post("/api/v1/laboratory-submissions", json=data, headers=laboratory)
            assert first.status_code == 202, first.text
            sid = first.json()["id"]
            again = client.post("/api/v1/laboratory-submissions", json=data, headers=laboratory)
            assert again.json()["duplicate"] and again.json()["id"] == sid
            view = client.get(f"/api/v1/submissions/{sid}").json()
            assert view["fields"]["outcome"] == "inconclusive"
            assert view["locators"]["outcome"][0]["locator"] == "2:result"
            original = client.get(f"/api/v1/submissions/{sid}/original")
            assert original.status_code == 200 and original.headers["content-disposition"].startswith("attachment;")

            hospital = sign_in(handles[1])
            assert client.get(f"/api/v1/submissions/{sid}").status_code == 404
            body = {"metadata": {"external_submission_id": "SYN-MOCK-TEST"},
                    "fields": {"patient_ref": "SYN-MOCK-PERSON", "symptoms": ["nausea"]}}
            assert client.post("/api/v1/sandbox/hospital-submissions", json=body).status_code == 401
            fixture = client.post("/api/v1/sandbox/hospital-submissions", json=body,
                                  headers={"Authorization": "Bearer " + token})
            assert fixture.status_code == 202, fixture.text
            again = client.post("/api/v1/sandbox/hospital-submissions", json=body,
                                headers={"Authorization": "Bearer " + token})
            assert again.json()["id"] == fixture.json()["id"] and again.json()["duplicate"]
            assert client.post(f"/api/v1/submissions/{sid}/review", json={
                "expected_version": 1, "decision": "accept", "reason": "Wrong role",
            }, headers=hospital).status_code == 403
            assert client.get("/api/v1/knowledge/profiles").status_code == 403

            reviewer = sign_in(handles[0])
            search = client.post("/api/v1/knowledge/search", json={
                "agent": "norovirus", "onset": {"lower_hours": 12, "upper_hours": 24},
                "symptoms": ["vomiting"], "keyword_only": True,
            }, headers=reviewer)
            assert search.status_code == 200, search.text
            assert search.json()["items"][0]["sources"]
            assert search.json()["corpus_version"] == "2026.12.23-1"
            assert client.post(f"/api/v1/submissions/{sid}/review", json={
                "expected_version": 1, "decision": "accept", "reason": "Read source",
            }, headers=reviewer).status_code == 422
            accepted = client.post(f"/api/v1/submissions/{sid}/review", json={
                "expected_version": 1, "decision": "accept", "reason": "Verified transcription and recorded limits",
                "acknowledged_unknowns": True,
            }, headers=reviewer)
            assert accepted.status_code == 200, accepted.text
            assert accepted.json()["state"] == "accepted"
            assert db.execute(text("""
                SELECT f.locator, t.outcome
                FROM field_provenance f JOIN laboratory_test_results t ON t.evidence_version_id = f.evidence_version_id
                JOIN evidence_versions v ON v.id = f.evidence_version_id
                WHERE v.evidence_id = :evidence AND f.field_path = '/outcome'
            """), {"evidence": accepted.json()["evidence_id"]}).one() == ("2:result", "inconclusive")
        transaction.rollback()
    engine.dispose()
