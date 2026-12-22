"""Versioned reports and a closed, synthetic evidence feedback workflow."""

from hashlib import sha256
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from trace_bite.api import Input
from trace_bite.investigation_api import Analyst, Reason, get_investigation, log_read, snapshot
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.reasoning_api import find_run
from trace_bite.reasoning_runs import save_run
from trace_bite.recommendations import recommendations
from trace_bite.report_feedback import create_report_version, ranking_difference, report_summary
from trace_bite.security import Database, Principal, audit, now, require_role

router = APIRouter(prefix="/api/v1", tags=["Recommendations and simulated report review"])
Reviewer = Annotated[Principal, Depends(require_role("reviewer"))]
Authority = Annotated[Principal, Depends(require_role("simulated_reviewer"))]


class RunSelection(Input):
    run_id: UUID


class ReportDecision(Input):
    decision: Literal["approved", "returned"]
    reason: Reason


class Recipient(Input):
    recipient_id: UUID


class RequestInput(Input):
    kind: Literal["records", "interviews", "laboratory", "inspection", "environmental"]
    summary: Reason


class ManualEvidence(Input):
    kind: Literal["inspection", "records", "environmental"]
    reference: str = Field(min_length=1, max_length=160)
    summary: Reason


class FeedbackInput(Input):
    request_id: UUID | None = None
    evidence_version_id: UUID | None = None
    record: ManualEvidence | None = None

    @model_validator(mode="after")
    def single_source(self):
        if (self.evidence_version_id is None) == (self.record is None):
            raise ValueError("Select one evidence version or enter one investigation record.")
        return self


class FeedbackDecision(Input):
    decision: Literal["accepted", "returned"]
    reason: Reason


def stable_digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def get_version(db, root, identifier):
    version = db.scalar(select(i.ReportVersion).where(i.ReportVersion.id == identifier,
                                                      i.ReportVersion.investigation_id == root.id))
    if not version:
        raise HTTPException(404, "Report version was not found.")
    return version


def first_report(db, investigation_id):
    return db.scalar(select(i.GovernmentReport.id).where(i.GovernmentReport.investigation_id == investigation_id)
                     .order_by(i.GovernmentReport.recorded_at).limit(1))


def request_view(row):
    return {"id": row.id, "delivery_id": row.delivery_id, "kind": row.kind,
            "summary": row.summary, "state": row.state, "requested_at": row.recorded_at}


def feedback_view(db, row, *, include_diff=False):
    run = db.get(i.FeedbackReanalysis, row.id)
    version = db.get(e.EvidenceVersion, row.submitted_version_id)
    source = db.get(e.EvidenceSource, db.get(e.Evidence, version.evidence_id).source_id)
    return {
        "id": row.id, "request_id": row.request_id, "submitted_version_id": row.submitted_version_id,
        "accepted_version_id": row.accepted_version_id, "state": row.state, "review_reason": row.review_reason,
        "source_kind": source.kind, "source_verification": version.verification,
        "record": source.raw_payload if source.kind == "simulated_feedback" else None,
        "source_reference": source.external_ref,
        "reanalysis_report_version_id": run.report_version_id if run else None,
        **({"difference": run.difference if run else None} if include_diff else {}),
    }


@router.get("/investigations/{investigation_id}/hypothesis-runs/{run_id}/recommendations")
def next_actions(investigation_id: UUID, run_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    run = find_run(db, root.id, run_id)
    result = {"run_id": run.id, "mode": "qualitative_rules", "items": recommendations(run.result_snapshot)}
    log_read(db, actor, root, "recommendations.read")
    return result


@router.get("/investigations/{investigation_id}/reports")
def reports(investigation_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    versions = [report_summary(db, row) for row in db.scalars(
        select(i.ReportVersion).where(i.ReportVersion.investigation_id == root.id)
        .order_by(i.ReportVersion.version.desc()).limit(100),
    )]
    deliveries = select(i.ReportDelivery.id).join(i.ReportVersion, i.ReportVersion.id == i.ReportDelivery.version_id)
    requests = [request_view(row) for row in db.scalars(select(i.AuthorityEvidenceRequest).where(
        i.AuthorityEvidenceRequest.delivery_id.in_(deliveries.where(i.ReportVersion.investigation_id == root.id))
    ).order_by(i.AuthorityEvidenceRequest.recorded_at.desc()).limit(100))]
    recipients = [
        {"id": row.id, "name": row.name} for row in db.scalars(select(r.Organisation).where(
            r.Organisation.kind == "sandbox", r.Organisation.is_synthetic.is_(True), r.Organisation.retired_at.is_(None),
        ).order_by(r.Organisation.name))
    ] if root.is_synthetic else []
    feedback = [feedback_view(db, row) for row in db.scalars(select(i.InvestigationFeedback).where(
        i.InvestigationFeedback.investigation_id == root.id
    ).order_by(i.InvestigationFeedback.recorded_at.desc()).limit(100))]
    log_read(db, actor, root, "reports.list")
    return {"versions": versions, "requests": requests, "recipients": recipients, "feedback": feedback}


@router.post("/investigations/{investigation_id}/reports", status_code=201)
def prepare_report(investigation_id: UUID, data: RunSelection, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    run = find_run(db, root.id, data.run_id)
    version, reused = create_report_version(db, root, actor, run)
    result = {**report_summary(db, version, include_snapshot=True), "reused": reused}
    log_read(db, actor, root, "reports.prepare")
    return result


@router.get("/investigations/{investigation_id}/reports/{version_id}")
def read_report(investigation_id: UUID, version_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    result = report_summary(db, get_version(db, root, version_id), include_snapshot=True)
    log_read(db, actor, root, "reports.read_version")
    return result


@router.post("/investigations/{investigation_id}/reports/{version_id}/review")
def review_report(investigation_id: UUID, version_id: UUID, data: ReportDecision, db: Database, actor: Reviewer):
    root = get_investigation(db, actor, investigation_id, lock=True)
    version = get_version(db, root, version_id)
    if version.authored_by == actor.user_id:
        raise HTTPException(403, "A separate assigned reviewer must review the report.")
    prior = db.get(i.ReportReview, version.id)
    if prior:
        if prior.decision != data.decision or prior.reason != data.reason:
            raise HTTPException(409, "This report version has a recorded decision.")
        return {"id": version.id, "review": prior.decision}
    db.add(i.ReportReview(version_id=version.id, reviewed_by=actor.user_id, decision=data.decision,
                          reason=data.reason, is_synthetic=root.is_synthetic))
    log_read(db, actor, root, "reports.review")
    return {"id": version_id, "review": data.decision}


@router.post("/investigations/{investigation_id}/reports/{version_id}/deliveries", status_code=201)
def deliver_report(investigation_id: UUID, version_id: UUID, data: Recipient, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    version = get_version(db, root, version_id)
    reviewed = db.get(i.ReportReview, version.id)
    org = db.get(r.Organisation, data.recipient_id)
    if not root.is_synthetic or not org or org.kind != "sandbox" or not org.is_synthetic or org.retired_at:
        raise HTTPException(404, "Simulated recipient was not found.")
    if not reviewed or reviewed.decision != "approved":
        raise HTTPException(409, "The version needs independent approval before simulated delivery.")
    delivery = db.scalar(select(i.ReportDelivery).where(i.ReportDelivery.version_id == version.id,
                                                        i.ReportDelivery.recipient_id == org.id))
    if not delivery:
        delivery = i.ReportDelivery(
            id=uuid4(), version_id=version.id, recipient_id=org.id, status="delivered",
            delivered_at=now(), receipt_ref="SIM-" + uuid4().hex, is_synthetic=True,
        )
        db.add(delivery)
        db.flush()
    result = {"id": delivery.id, "receipt": delivery.receipt_ref, "status": delivery.status, "simulated": True}
    log_read(db, actor, root, "reports.deliver_to_academic_sandbox")
    return result


def sandbox_owner(db, actor):
    org = db.get(r.Organisation, actor.organisation_id) if actor.organisation_id else None
    if not org or org.kind != "sandbox" or not org.is_synthetic or not actor.is_synthetic:
        raise HTTPException(403, "Use an authorised academic simulation account.")
    return org.id


@router.get("/sandbox/inbox")
def inbox(db: Database, actor: Authority):
    owner = sandbox_owner(db, actor)
    items = []
    for delivery, version in db.execute(select(i.ReportDelivery, i.ReportVersion)
        .join(i.ReportVersion, i.ReportVersion.id == i.ReportDelivery.version_id)
        .where(i.ReportDelivery.recipient_id == owner, i.ReportDelivery.status == "delivered",
               i.ReportDelivery.is_synthetic.is_(True), i.ReportVersion.is_synthetic.is_(True))
        .order_by(i.ReportDelivery.delivered_at.desc()).limit(100)):
        requests = [request_view(row) for row in db.scalars(select(i.AuthorityEvidenceRequest)
                    .where(i.AuthorityEvidenceRequest.delivery_id == delivery.id)
                    .order_by(i.AuthorityEvidenceRequest.recorded_at).limit(20))]
        items.append({"delivery_id": delivery.id, "receipt": delivery.receipt_ref, "received_at": delivery.delivered_at,
                      "report": report_summary(db, version, include_snapshot=True), "requests": requests})
    audit(db, actor, "sandbox.read_inbox", "organisation", owner)
    db.commit()
    return {"simulated": True, "items": items}


@router.post("/sandbox/deliveries/{delivery_id}/requests", status_code=201)
def request_evidence(delivery_id: UUID, data: RequestInput, db: Database, actor: Authority):
    owner = sandbox_owner(db, actor)
    delivery = db.scalar(select(i.ReportDelivery).where(
        i.ReportDelivery.id == delivery_id, i.ReportDelivery.recipient_id == owner,
        i.ReportDelivery.is_synthetic.is_(True), i.ReportDelivery.status == "delivered",
    ).with_for_update())
    if not delivery:
        raise HTTPException(404, "Simulated delivery was not found.")
    digest = stable_digest(data.model_dump())
    row = db.scalar(select(i.AuthorityEvidenceRequest).where(
        i.AuthorityEvidenceRequest.delivery_id == delivery.id, i.AuthorityEvidenceRequest.request_key == digest,
    ))
    if not row:
        row = i.AuthorityEvidenceRequest(
            id=uuid4(), delivery_id=delivery.id, requested_by=actor.user_id, **data.model_dump(),
            request_key=digest, state="open", is_synthetic=True,
        )
        db.add(row)
        db.flush()
        audit(db, actor, "sandbox.request_evidence", "authority_evidence_request", row.id)
    result = request_view(row)
    db.commit()
    return result


def get_request(db, root, request_id):
    row = db.scalar(select(i.AuthorityEvidenceRequest)
        .join(i.ReportDelivery, i.ReportDelivery.id == i.AuthorityEvidenceRequest.delivery_id)
        .join(i.ReportVersion, i.ReportVersion.id == i.ReportDelivery.version_id)
        .where(i.AuthorityEvidenceRequest.id == request_id, i.ReportVersion.investigation_id == root.id))
    if not row:
        raise HTTPException(404, "Evidence request was not found.")
    return row


def get_feedback(db, root, feedback_id):
    row = db.scalar(select(i.InvestigationFeedback).where(
        i.InvestigationFeedback.id == feedback_id, i.InvestigationFeedback.investigation_id == root.id,
    ).with_for_update())
    if not row:
        raise HTTPException(404, "Evidence feedback was not found.")
    return row


def scoped_version(db, root, actor, identifier):
    if identifier in snapshot(db, root).history:
        return db.get(e.EvidenceVersion, identifier)
    if root.is_synthetic and actor.is_synthetic:
        version = db.scalar(select(e.EvidenceVersion)
            .join(e.Evidence, e.Evidence.id == e.EvidenceVersion.evidence_id)
            .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
            .where(e.EvidenceVersion.id == identifier, e.EvidenceVersion.is_synthetic.is_(True),
                   e.EvidenceSource.is_synthetic.is_(True), e.EvidenceSource.kind.in_(("laboratory", "hospital", "inspection")),
                   e.EvidenceVersion.verification == "verified"))
        if version:
            return version
    raise HTTPException(404, "Evidence was not found in the authorised investigation scope.")


def manual_version(db, root, actor, record):
    source = e.EvidenceSource(
        id=uuid4(), kind="simulated_feedback", submitted_by=actor.user_id, external_ref=record.reference,
        raw_payload=record.model_dump(), media_type="application/json", is_synthetic=root.is_synthetic,
    )
    db.add(source)
    db.flush()
    fact = e.Evidence(
        id=uuid4(), source_id=source.id, is_synthetic=root.is_synthetic,
        category={"inspection": "inspection", "records": "traceback", "environmental": "environmental"}[record.kind],
    )
    db.add(fact)
    db.flush()
    version = e.EvidenceVersion(id=uuid4(), evidence_id=fact.id, version=1, verification="unverified",
                                reason="Investigator added a record for feedback review.", is_synthetic=root.is_synthetic)
    db.add(version)
    db.flush()
    for key, value in record.model_dump().items():
        db.add(e.FieldProvenance(
            evidence_version_id=version.id, field_path="/" + key, locator="/" + key, locator_kind="json_pointer",
            value_state="known", raw_value=value, normalized_value=value, transform_version="feedback-v1",
            is_synthetic=root.is_synthetic,
        ))
    return version


@router.post("/investigations/{investigation_id}/feedback", status_code=201)
def stage_feedback(investigation_id: UUID, data: FeedbackInput, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    fingerprint = stable_digest(str(data.evidence_version_id) if data.evidence_version_id else data.record.model_dump())
    same = db.scalar(select(i.InvestigationFeedback).where(
        i.InvestigationFeedback.investigation_id == root.id, i.InvestigationFeedback.intake_fingerprint == fingerprint,
    ))
    if same:
        if same.request_id != data.request_id:
            raise HTTPException(409, "This evidence already has a feedback entry for this investigation.")
        return {**feedback_view(db, same), "reused": True}
    if data.request_id and get_request(db, root, data.request_id).state != "open":
        raise HTTPException(409, "The evidence request is closed.")
    version = (scoped_version(db, root, actor, data.evidence_version_id) if data.evidence_version_id
               else manual_version(db, root, actor, data.record))
    if version.verification == "rejected":
        raise HTTPException(422, "Use a reviewable evidence version.")
    row = i.InvestigationFeedback(
        id=uuid4(), investigation_id=root.id, request_id=data.request_id, submitted_version_id=version.id,
        submitted_by=actor.user_id, intake_fingerprint=fingerprint, state="pending", is_synthetic=root.is_synthetic,
    )
    db.add(row)
    db.flush()
    result = {**feedback_view(db, row), "reused": False}
    log_read(db, actor, root, "feedback.stage")
    return result


def reviewed_version(db, row, actor, reason):
    original = db.get(e.EvidenceVersion, row.submitted_version_id)
    if original.verification == "verified":
        return original.id
    source = db.get(e.EvidenceSource, db.get(e.Evidence, original.evidence_id).source_id)
    if source.kind != "simulated_feedback":
        raise HTTPException(422, "Complete the corresponding source review before accepting this evidence.")
    current = db.scalar(select(e.EvidenceVersion.version).where(e.EvidenceVersion.evidence_id == original.evidence_id)
                        .order_by(e.EvidenceVersion.version.desc()).limit(1))
    if current != original.version:
        raise HTTPException(409, "This evidence version has changed.")
    result = e.EvidenceVersion(
        id=uuid4(), evidence_id=original.evidence_id, version=original.version + 1,
        verification="verified", reviewed_by=actor.user_id, reason=reason, is_synthetic=row.is_synthetic,
    )
    db.add(result)
    db.flush()
    for field in db.scalars(select(e.FieldProvenance).where(e.FieldProvenance.evidence_version_id == original.id)).all():
        payload = {key: getattr(field, key) for key in ("field_path", "locator_kind", "locator", "value_state",
                                                       "raw_value", "normalized_value", "transform_version")}
        db.add(e.FieldProvenance(evidence_version_id=result.id, is_synthetic=row.is_synthetic, **payload))
    return result.id


@router.post("/investigations/{investigation_id}/feedback/{feedback_id}/review")
def approve_feedback(investigation_id: UUID, feedback_id: UUID, data: FeedbackDecision, db: Database, actor: Reviewer):
    root = get_investigation(db, actor, investigation_id, lock=True)
    row = get_feedback(db, root, feedback_id)
    if row.submitted_by == actor.user_id:
        raise HTTPException(403, "A separate reviewer must review this feedback.")
    if row.state != "pending":
        if row.state == data.decision and row.review_reason == data.reason:
            return feedback_view(db, row)
        raise HTTPException(409, "This feedback already has a review decision.")
    if data.decision == "accepted":
        row.accepted_version_id = reviewed_version(db, row, actor, data.reason)
    row.state, row.review_reason, row.reviewed_by = data.decision, data.reason, actor.user_id
    if data.decision == "accepted":
        db.execute(insert(i.InvestigationEvidence).values([
            {"investigation_id": root.id, "evidence_version_id": version_id, "linked_by": actor.user_id,
             "reason": data.reason, "is_synthetic": root.is_synthetic}
            for version_id in sorted({row.accepted_version_id, row.submitted_version_id})
        ]).on_conflict_do_nothing(index_elements=["investigation_id", "evidence_version_id"]))
        if row.request_id:
            get_request(db, root, row.request_id).state = "fulfilled"
    result = feedback_view(db, row)
    log_read(db, actor, root, "feedback.review")
    return result


@router.get("/investigations/{investigation_id}/feedback/{feedback_id}")
def read_feedback(investigation_id: UUID, feedback_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    row = get_feedback(db, root, feedback_id)
    result = feedback_view(db, row, include_diff=True)
    log_read(db, actor, root, "feedback.read")
    return result


@router.post("/investigations/{investigation_id}/feedback/{feedback_id}/reanalyze", status_code=201)
def reanalyze(investigation_id: UUID, feedback_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    row = get_feedback(db, root, feedback_id)
    if row.state != "accepted":
        raise HTTPException(409, "Approve the feedback before reanalysis.")
    existing = db.get(i.FeedbackReanalysis, row.id)
    if existing:
        return {**feedback_view(db, row, include_diff=True), "reused": True}
    parent = first_report(db, root.id)
    previous_version = db.scalar(select(i.ReportVersion).where(i.ReportVersion.report_id == parent)
                                 .order_by(i.ReportVersion.version.desc()).limit(1)) if parent else None
    previous = find_run(db, root.id, previous_version.run_id) if previous_version else None
    config = previous.configuration if previous else {}
    run, same_run = save_run(
        db, root, actor, lookback_days=config.get("lookback_days", 30),
        study_id=UUID(config["study_id"]) if config.get("study_id") else None,
    )
    difference = ranking_difference(previous, run)
    version, same_version = create_report_version(db, root, actor, run, difference=difference)
    db.add(i.FeedbackReanalysis(
        feedback_id=row.id, run_id=run.id, report_version_id=version.id,
        previous_version_id=previous_version.id if previous_version else None,
        difference=difference, is_synthetic=root.is_synthetic,
    ))
    db.flush()
    result = {**feedback_view(db, row, include_diff=True), "reused": same_run and same_version}
    log_read(db, actor, root, "feedback.reanalyze_with_fixed_model")
    return result
