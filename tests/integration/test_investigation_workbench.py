import os
from secrets import token_urlsafe
from uuid import uuid4

import pytest
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from database.seeds.demo_accounts import demo_reviewer
from database.seeds.synthetic import day, fixture_id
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
                reviewer = demo_reviewer(session)
                professionals = session.scalars(select(r.User).where(r.User.handle.in_((
                    "syn-laboratory-01-representative", "syn-laboratory-02-representative", "syn-sandbox-01-representative",
                )))).all()
                for user in (investigator, outsider, reviewer, *professionals):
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
    dashboard_before = client.get("/api/v1/investigator/overview").json()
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
    dashboard_after = client.get("/api/v1/investigator/overview").json()
    assert dashboard_after["reported_people"] == dashboard_before["reported_people"] - 1
    assert dashboard_after["complaints"] == dashboard_before["complaints"]
    assert after["case_count"] == before["case_count"] - 1
    assert after["original_case_count"] == before["original_case_count"]
    assert len(after["evidence"]) == len(before["evidence"])
    assert next(row for row in after["findings"] if row["id"] == conflict["id"])["review"]["decision"] == "retain_uncertainty"


def test_dated_backward_and_forward_trace_different_batches(workbench):
    client, connection, password = workbench
    sign_in(client, password)
    cutoff = day(0)
    identity = uuid4()
    first_product = fixture_id(r.SupplierProduct, 0)
    different_batch = fixture_id(r.ProductBatch, 30)
    outside_branch = fixture_id(r.Branch, 3)
    with Session(connection, join_transaction_mode="create_savepoint") as db, db.begin():
        logical = r.Delivery(id=uuid4(), reference_code="SYN-TRACE-OTHER", is_synthetic=True)
        db.add(logical)
        db.flush()
        db.add(r.DeliveryRevision(id=identity, delivery_id=logical.id, revision=1, product_id=first_product,
                                  batch_id=different_batch, batch_state="known", delivered_at=cutoff,
                                  effective_from=cutoff, recorded_at=cutoff, recorded_by=fixture_id(r.User,"investigator"),
                                  reason="Control lot from the same supplier",is_synthetic=True))
        db.flush()
        db.add(r.DeliveryRecipient(delivery_revision_id=identity, branch_id=outside_branch, quantity=2, unit="kg",
                                   purchase_link_state="missing",is_synthetic=True))
    seed_batch = fixture_id(r.ProductBatch, 0)
    forward = client.get(endpoint(0)+"/trace", params={"batch_id":str(seed_batch)})
    assert forward.status_code == 200, forward.text
    data = forward.json()
    recipients = {row["branch"]["id"] for row in data["distribution"]["recipients"]}
    assert recipients == {str(fixture_id(r.Branch,n)) for n in (0,1,2)}
    assert str(outside_branch) not in recipients
    assert all(row["id"] != "batch:"+str(different_batch) for row in data["nodes"])
    back = client.get(endpoint(0)+"/trace", params={"case_id":str(fixture_id(e.Case,"C000"))})
    assert back.status_code == 200, back.text
    assert any(row["id"] == "batch:"+str(seed_batch) for row in back.json()["nodes"])
    assert any(row["relation"] == "possible_ingredient_use" and row["state"] == "candidate" for row in back.json()["edges"])
    assert all(node["label"] != "Recipe revision 2" for node in back.json()["nodes"])
    assert back.json()["paths"]


def test_candidate_scenarios_and_comparison_limitations(workbench):
    client, _, password = workbench
    headers = sign_in(client,password)
    for scenario in (0,1,4,5):
        response = client.post(endpoint(scenario)+"/analysis", json={}, headers=headers)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["study"]["state"] == "unavailable" and result["baseline"]["state"] == "unavailable"
        assert result["timing"]["catalog_version"]
        assert all(cluster["status"]=="candidate_for_review" for cluster in result["clusters"])
        if scenario == 0:
            assert any(pattern["kind"]=="batch" for cluster in result["clusters"] for pattern in cluster["patterns"])
        elif scenario == 1:
            assert any(pattern["kind"]=="branch" for cluster in result["clusters"] for pattern in cluster["patterns"])
        elif scenario == 4:
            assert not result["clusters"] and result["missing_timing_or_symptoms"] > 0
        else:
            assert result["unclustered_case_ids"] and all(cluster["signal_level"]=="geotemporal_only" for cluster in result["clusters"])


def test_study_api_accepts_explicit_verified_comparison_data(workbench):
    client, connection, password = workbench
    headers = sign_in(client,password)
    source_id, evidence_id, version_id = uuid4(), uuid4(), uuid4()
    analyst = fixture_id(r.User,"investigator")
    with Session(connection, join_transaction_mode="create_savepoint") as db, db.begin():
        db.add(e.EvidenceSource(id=source_id, kind="registry", submitted_by=analyst, is_synthetic=True,
                                raw_payload={"study":"Synthetic documented comparison roster"},
                                media_type="application/json"))
        db.flush()
        db.add(e.Evidence(id=evidence_id, source_id=source_id, category="exposure", is_synthetic=True))
        db.flush()
        db.add(e.EvidenceVersion(id=version_id,evidence_id=evidence_id,version=1,
                                 verification="verified",reviewed_by=analyst,reason="Reviewed synthetic roster",is_synthetic=True))
        db.flush()
        db.add(i.InvestigationEvidence(investigation_id=fixture_id(i.Investigation,0),evidence_version_id=version_id,
                                       linked_by=analyst,reason="Study documentation",is_synthetic=True))
    body = {"design":"cohort","population":"Known synthetic cohort","case_definition":"Documented symptomatic case",
            "exposure_definition":"Documented meal exposure","complete":True,"evidence_version_id":str(version_id),
            "exposed_ill":20,"exposed_well":30,"unexposed_ill":10,"unexposed_well":40}
    response = client.post(endpoint(0)+"/studies",json=body,headers=headers)
    assert response.status_code==201,response.text
    analysis = client.post(endpoint(0)+"/analysis",json={"study_id":response.json()["id"]},headers=headers)
    assert analysis.status_code==200,analysis.text
    assert analysis.json()["study"]["relative_risk"]["value"]==pytest.approx(2)
    denied = client.post(endpoint(1)+"/analysis",json={"study_id":response.json()["id"]},headers=headers)
    assert denied.status_code==404


def test_hypothesis_runs_freeze_label_free_scenarios_and_reuse_identical_inputs(workbench):
    client, _, password = workbench
    headers = sign_in(client, password)
    for scenario in range(6):
        url = endpoint(scenario) + "/hypothesis-runs"
        created = client.post(url, json={}, headers=headers)
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["result"]["unknown_source_retained"]
        assert all(item["posterior"] is None for item in run["result"]["hypotheses"])
        assert len(run["result"]["sensitivity"]) == 6
        if scenario == 0:
            assert any(row["kind"] == "shared_batch" and row["supply_chain_paths"] for row in run["result"]["hypotheses"])
            again = client.post(url, json={}, headers=headers)
            assert again.status_code == 201, again.text
            assert again.json()["id"] == run["id"] and again.json()["reused"]
            assert client.get(endpoint(1) + "/hypothesis-runs/" + run["id"]).status_code == 404
        if scenario == 4:
            assert run["result"]["outcome"] == "insufficient_evidence"
        detail = client.get(url + "/" + run["id"])
        assert detail.status_code == 200 and detail.json()["result"] == run["result"]


def test_simulated_review_feedback_changes_leading_source_and_preserves_versions(workbench):
    client, _, password = workbench
    base = endpoint(0)
    analyst = sign_in(client, password)

    def post(path, body, headers, expected=201):
        response = client.post(path, json=body, headers=headers)
        assert response.status_code == expected, response.text
        return response.json()

    initial = post(base + "/hypothesis-runs", {}, analyst)
    advice = client.get(base + f"/hypothesis-runs/{initial['id']}/recommendations").json()
    assert advice["mode"] == "qualitative_rules"
    assert advice["items"][0]["id"] == "purchase_trace"
    assert all(item["information_gain_bits"] is None and item["hypothesis_ids"] for item in advice["items"])
    draft = post(base + "/reports", {"run_id": initial["id"]}, analyst)
    version_url = base + "/reports/" + draft["id"]
    assert draft["snapshot"]["statistics"]["case_count"] == initial["result"]["affected_case_groups"]
    overview = client.get("/api/v1/investigator/overview")
    assert overview.status_code == 200, overview.text
    assert overview.json()["reported_people"] > 0
    assert overview.json()["candidate"] + overview.json()["active"] > 0
    graph = client.get(base + "/graph", params={"restaurant_id": str(fixture_id(r.Restaurant, 0))})
    assert graph.status_code == 200, graph.text
    assert {node["id"] for node in graph.json()["nodes"] if node["kind"] == "restaurant"} == {
        "restaurant:" + str(fixture_id(r.Restaurant, 0)),
    }
    action_url = base + f"/hypothesis-runs/{initial['id']}/recommendations/{advice['items'][0]['id']}"
    post(action_url, {"state": "reviewed", "reason": "Reviewed records request"}, analyst, 200)
    assert client.get(base + f"/hypothesis-runs/{initial['id']}/recommendations").json()["items"][0]["state"] == "reviewed"
    recipients = client.get(base + "/reports").json()["recipients"]
    recipient = {"recipient_id": recipients[0]["id"]}
    post(version_url + "/deliveries", recipient, analyst, 409)
    post(version_url + "/review", {"decision": "approved", "reason": "Synthetic independent review"}, analyst, 403)
    reviewer = sign_in(client, password, "synthetic-platform-reviewer")
    post(version_url + "/review", {"decision": "approved", "reason": "Synthetic independent review"}, reviewer, 200)
    exported = client.get(version_url + "/export/json").json()
    assert exported["snapshot"] == draft["snapshot"] and exported["version"] == 1
    assert exported["snapshot"]["statistics"]["geography"]
    assert all(cell["case_groups"] >= 3 for cell in exported["snapshot"]["statistics"]["geography"])
    pdf = client.get(version_url + "/export/pdf")
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    with pymupdf.open(stream=pdf.content, filetype="pdf") as document:
        content = "\n".join(page.get_text() for page in document)
        assert "ACADEMIC DECISION SUPPORT" in content and str(fixture_id(i.Investigation, 0)) in content
        assert "Evidence appendix" in content and str(draft["snapshot"]["affected_case_groups"]) in content
    sign_in(client, password, "synthetic-unassigned-test")
    assert client.get(version_url + "/export/pdf").status_code == 404
    assert client.get(version_url + "/export/json").status_code == 404
    assert client.get("/api/v1/investigator/overview").json()["recent"] == []
    analyst = sign_in(client, password)
    delivered = post(version_url + "/deliveries", recipient, analyst)
    assert post(version_url + "/deliveries", recipient, analyst)["id"] == delivered["id"]

    sandbox = sign_in(client, password, "syn-sandbox-01-representative")
    received = client.get("/api/v1/sandbox/inbox").json()["items"]
    assert received[0]["report"]["id"] == draft["id"]
    assert received[0]["report"]["snapshot"]["audience"] == "simulated_academic_authority"
    assert client.get(base + "/reports").status_code == 403
    assert client.get("/api/v1/investigator/overview").status_code == 403
    ack_url = "/api/v1/sandbox/deliveries/" + delivered["id"] + "/acknowledge"
    ack = post(ack_url, {}, sandbox, 200)
    assert ack["acknowledged_at"] and post(ack_url, {}, sandbox, 200)["acknowledged_at"] == ack["acknowledged_at"]
    assert client.get("/api/v1/sandbox/deliveries/" + delivered["id"] + "/export/json").json()["snapshot"] == draft["snapshot"]
    request_path = "/api/v1/sandbox/deliveries/" + delivered["id"] + "/requests"
    request_body = {"kind": "laboratory", "summary": "Review existing independent synthetic environmental findings."}
    request = post(request_path, request_body, sandbox)
    assert post(request_path, request_body, sandbox)["id"] == request["id"]

    analyst = sign_in(client, password)
    professional = post(base + "/professional-requests", {
        "organisation_id": str(fixture_id(r.Organisation, "SYN-LABORATORY-01")),
        "summary": "Review an already collected synthetic laboratory record.",
    }, analyst)
    sign_in(client, password, "syn-laboratory-02-representative")
    assert client.get("/api/v1/professional-requests").json()["items"] == []
    lab = sign_in(client, password, "syn-laboratory-01-representative")
    assert client.get("/api/v1/professional-requests").json()["items"][0]["id"] == professional["id"]
    submission = post("/api/v1/laboratory-submissions", {
        "metadata": {"external_submission_id": "SYN-FEEDBACK-WATER"},
        "fields": {"sample_id": "SYN-FEEDBACK-WATER", "sample_type": "water",
                   "branch_id": str(fixture_id(r.Branch, 0)), "outcome": "positive"},
    }, lab, 202)
    response_url = "/api/v1/professional-requests/" + professional["id"] + "/response"
    post(response_url, {"submission_id": submission["id"]}, lab, 200)
    analyst = sign_in(client, password)
    submission_url = "/api/v1/submissions/" + submission["id"]
    post(submission_url + "/review", {"expected_version": 1, "decision": "accept",
         "reason": "Reviewed synthetic document and its limitations", "acknowledged_unknowns": True}, analyst, 200)
    evidence_id = client.get(submission_url).json()["evidence_version_id"]
    body = {"request_id": request["id"], "evidence_version_id": evidence_id}
    feedback = post(base + "/feedback", body, analyst)
    assert post(base + "/feedback", body, analyst)["id"] == feedback["id"]
    feedback_url = base + "/feedback/" + feedback["id"]
    post(feedback_url + "/reanalyze", {}, analyst, 409)
    assert post(base + "/hypothesis-runs", {}, analyst)["id"] == initial["id"]

    reviewer = sign_in(client, password, "synthetic-platform-reviewer")
    accepted = post(feedback_url + "/review", {"decision": "accepted", "reason": "Reviewed scope and source linkage"}, reviewer, 200)
    assert accepted["accepted_version_id"] == evidence_id
    analyst = sign_in(client, password)
    updated = post(feedback_url + "/reanalyze", {}, analyst)
    difference = updated["difference"]
    assert difference["model_version_unchanged"]
    assert difference["previous_leading_source_key"].startswith("shared_batch:")
    assert difference["current_leading_source_key"].startswith("water:")
    assert evidence_id in difference["new_evidence_version_ids"]
    assert any(evidence_id in change["direct_new_evidence_version_ids"] for change in difference["hypothesis_changes"])
    newer = client.get(base + "/reports/" + updated["reanalysis_report_version_id"]).json()
    assert newer["version"] == 2 and newer["predecessor_id"] == draft["id"] and newer["review"] == "draft"
    assert client.get(version_url).json()["snapshot"] == draft["snapshot"]
    assert post(feedback_url + "/reanalyze", {}, analyst)["reanalysis_report_version_id"] == newer["id"]
    assert client.get(base + "/reports").json()["requests"][0]["state"] == "fulfilled"


def test_manual_feedback_preserves_unverified_original(workbench):
    client, _, password = workbench
    base = endpoint(4)
    analyst = sign_in(client, password)
    staged = client.post(base + "/feedback", json={"record": {"kind": "inspection",
        "reference": "SYN-REVIEW-ONE", "summary": "Synthetic inspection record requiring review."}}, headers=analyst)
    assert staged.status_code == 201, staged.text
    row = staged.json()
    reviewer = sign_in(client, password, "synthetic-platform-reviewer")
    accepted = client.post(base + "/feedback/" + row["id"] + "/review",
        json={"decision": "accepted", "reason": "Source record reviewed"}, headers=reviewer)
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["accepted_version_id"] != row["submitted_version_id"]
