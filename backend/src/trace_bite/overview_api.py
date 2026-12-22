"""Overview and assigned professional follow-up endpoints."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select

from trace_bite.api import Input
from trace_bite.case_matching import canonical_cases
from trace_bite.investigation_api import Analyst, Reason, get_investigation, log_read
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.persistence.models.runtime import ProfessionalSubmission
from trace_bite.security import Database, Principal, audit, now, require_role

router = APIRouter(prefix="/api/v1", tags=["Investigator overview and evidence requests"])
Institution = Annotated[Principal, Depends(require_role("hospital_representative", "laboratory_representative"))]


@router.get("/investigator/overview")
def overview(db: Database, actor: Analyst):
    assigned = select(i.InvestigationAssignment.investigation_id).where(i.InvestigationAssignment.user_id == actor.user_id,
                     i.InvestigationAssignment.role_code.in_(actor.roles))
    roots = select(i.Investigation.id).where(i.Investigation.id.in_(assigned),
                                            i.Investigation.is_synthetic == actor.is_synthetic).correlate(None)
    assigned_case_ids = select(i.InvestigationCase.case_id).where(i.InvestigationCase.investigation_id.in_(roots))
    explicit_evidence = select(i.InvestigationEvidence.evidence_version_id).where(i.InvestigationEvidence.investigation_id.in_(roots))
    evidence_scope = select(e.Evidence.id).join(e.EvidenceVersion, e.EvidenceVersion.evidence_id == e.Evidence.id).where(
        e.Evidence.is_synthetic == actor.is_synthetic,
        or_(e.Evidence.case_id.in_(assigned_case_ids), e.EvidenceVersion.id.in_(explicit_evidence)),
    )
    source_ids = select(e.Evidence.source_id).where(e.Evidence.id.in_(evidence_scope))
    sources = select(e.EvidenceSource.id, e.EvidenceSource.kind).where(e.EvidenceSource.is_synthetic == actor.is_synthetic)
    # The existing synthetic investigator intake permission covers the synthetic queue.
    queue_scope = actor.is_synthetic and "investigator" in actor.roles
    if not queue_scope:
        sources = sources.where(e.EvidenceSource.id.in_(source_ids))
    source = sources.subquery()
    totals = dict(db.execute(select(source.c.kind, func.count()).group_by(source.c.kind)).all())
    reported_case_ids = select(e.Evidence.case_id).where(
        e.Evidence.source_id.in_(select(source.c.id).where(source.c.kind.in_(("complaint", "hospital")))),
        e.Evidence.case_id.is_not(None),
    )
    cases = dict(db.execute(select(e.Case.id, e.Case.person_id).where(e.Case.id.in_(reported_case_ids))).all())
    person_representatives = {}
    pairs = []
    for case_id, person_id in sorted(cases.items()):
        representative = person_representatives.setdefault(person_id, case_id)
        if case_id != representative:
            pairs.append((representative, case_id, "a"))
    decisions = db.execute(select(e.DuplicateCaseMatch.case_a_id, e.DuplicateCaseMatch.case_b_id,
                                  e.DuplicateDecision.decision, e.DuplicateDecision.keep_side)
                           .join(e.DuplicateDecision, e.DuplicateDecision.match_id == e.DuplicateCaseMatch.id)
                           .where(e.DuplicateCaseMatch.case_a_id.in_(reported_case_ids),
                                  e.DuplicateCaseMatch.case_b_id.in_(reported_case_ids))
                           .distinct(e.DuplicateCaseMatch.id).order_by(e.DuplicateCaseMatch.id, e.DuplicateDecision.revision.desc()))
    pairs.extend((first, second, keep) for first, second, decision, keep in decisions if decision == "merge")
    people = canonical_cases(cases, pairs)
    reported = len(people)
    latest = select(e.EvidenceVersion.id).distinct(e.EvidenceVersion.evidence_id).order_by(e.EvidenceVersion.evidence_id, e.EvidenceVersion.version.desc())
    verified_cases = set(db.scalars(select(e.Case.id).select_from(e.Case).join(e.Evidence, e.Evidence.case_id == e.Case.id)
                         .join(e.EvidenceVersion, e.EvidenceVersion.evidence_id == e.Evidence.id)
                         .where(e.Evidence.source_id.in_(select(source.c.id)), e.EvidenceVersion.id.in_(latest), e.EvidenceVersion.verification == "verified",
                                e.Case.status == "symptomatic")))
    verified = sum(any(case in verified_cases for case in members) for members in people.values())
    states = dict(db.execute(select(i.Investigation.status, func.count()).where(i.Investigation.id.in_(roots))
                             .group_by(i.Investigation.status)).all())
    waiting = set(db.scalars(select(i.InvestigationFeedback.investigation_id).where(
        i.InvestigationFeedback.investigation_id.in_(roots), i.InvestigationFeedback.state == "pending")))
    waiting.update(db.scalars(select(i.ReportVersion.investigation_id).join(i.ReportDelivery, i.ReportDelivery.version_id == i.ReportVersion.id)
                  .join(i.AuthorityEvidenceRequest, i.AuthorityEvidenceRequest.delivery_id == i.ReportDelivery.id).where(i.ReportVersion.investigation_id.in_(roots),
                                                          i.AuthorityEvidenceRequest.state == "open")))
    waiting.update(db.scalars(select(i.ProfessionalEvidenceRequest.investigation_id).where(
        i.ProfessionalEvidenceRequest.investigation_id.in_(roots), i.ProfessionalEvidenceRequest.responded_at.is_(None))))
    activity = [select(func.max(table.recorded_at)).where(table.investigation_id == i.Investigation.id)
                .correlate(i.Investigation).scalar_subquery() for table in (
                    i.AnalysisRun, i.InvestigationEvidence, i.InvestigationFeedback, i.ReportVersion, i.ProfessionalEvidenceRequest,
                )]
    updated = func.greatest(i.Investigation.recorded_at, *activity)
    recent = db.execute(select(i.Investigation.id, i.Investigation.title, i.Investigation.status, updated.label("updated_at"))
                        .where(i.Investigation.id.in_(roots)).order_by(updated.desc()).limit(10))
    result = {"scope": "synthetic intake plus assigned investigations" if queue_scope else "assigned evidence",
              "reported_people": reported, "verified_symptomatic_people": verified,
              "complaints": totals.get("complaint", 0), "hospital": totals.get("hospital", 0),
              "laboratory": totals.get("laboratory", 0), "candidate": states.get("candidate", 0),
              "active": states.get("open", 0), "awaiting_evidence": len(waiting),
              "recent": [dict(row._mapping) for row in recent],
              "limitations": "Unique pseudonymous people may include unresolved duplicate identities. Verified evidence does not establish a confirmed outbreak."}
    audit(db, actor, "overview.read", "user", actor.user_id)
    db.commit()
    return result


class RequestBody(Input):
    organisation_id: UUID
    summary: Reason


class ResponseBody(Input):
    submission_id: UUID


def request_view(row):
    return {"id": row.id, "investigation_id": row.investigation_id, "organisation_id": row.organisation_id,
            "summary": row.summary, "requested_at": row.recorded_at,
            "response_submission_id": row.response_submission_id, "responded_at": row.responded_at}


@router.get("/investigations/{investigation_id}/professional-requests")
def investigator_requests(investigation_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    items = [request_view(row) for row in db.scalars(select(i.ProfessionalEvidenceRequest).where(
        i.ProfessionalEvidenceRequest.investigation_id == root.id).order_by(i.ProfessionalEvidenceRequest.recorded_at.desc()))]
    recipients = [{"id": row.id, "name": row.name, "kind": row.kind} for row in db.scalars(select(r.Organisation).where(
        r.Organisation.kind.in_(("hospital", "laboratory")), r.Organisation.is_synthetic.is_(True),
        r.Organisation.retired_at.is_(None)))] if root.is_synthetic else []
    log_read(db, actor, root, "professional_requests.read")
    return {"items": items, "recipients": recipients}


@router.post("/investigations/{investigation_id}/professional-requests", status_code=201)
def create_request(investigation_id: UUID, data: RequestBody, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    org = db.get(r.Organisation, data.organisation_id)
    if not root.is_synthetic or not org or not org.is_synthetic or org.kind not in ("hospital", "laboratory") or org.retired_at:
        raise HTTPException(404, "Synthetic professional recipient was not found.")
    row = db.scalar(select(i.ProfessionalEvidenceRequest).where(
        i.ProfessionalEvidenceRequest.investigation_id == root.id, i.ProfessionalEvidenceRequest.organisation_id == org.id,
        i.ProfessionalEvidenceRequest.summary == data.summary, i.ProfessionalEvidenceRequest.responded_at.is_(None)))
    if row is None:
        row = i.ProfessionalEvidenceRequest(id=uuid4(), investigation_id=root.id, organisation_id=org.id,
                                            requested_by=actor.user_id, summary=data.summary, is_synthetic=True)
        db.add(row)
        db.flush()
    result = request_view(row)
    log_read(db, actor, root, "professional_requests.create")
    return result


@router.get("/professional-requests")
def institution_requests(db: Database, actor: Institution):
    rows = db.scalars(select(i.ProfessionalEvidenceRequest).where(
        i.ProfessionalEvidenceRequest.organisation_id == actor.organisation_id,
        i.ProfessionalEvidenceRequest.is_synthetic == actor.is_synthetic).order_by(i.ProfessionalEvidenceRequest.recorded_at.desc()))
    result = {"items": [request_view(row) for row in rows]}
    audit(db, actor, "professional_requests.read_own", "user", actor.user_id)
    db.commit()
    return result


@router.post("/professional-requests/{request_id}/response")
def respond(request_id: UUID, data: ResponseBody, db: Database, actor: Institution):
    row = db.scalar(select(i.ProfessionalEvidenceRequest).where(i.ProfessionalEvidenceRequest.id == request_id,
                     i.ProfessionalEvidenceRequest.organisation_id == actor.organisation_id,
                     i.ProfessionalEvidenceRequest.is_synthetic == actor.is_synthetic).with_for_update())
    submission = db.scalar(select(ProfessionalSubmission).where(ProfessionalSubmission.id == data.submission_id,
                           ProfessionalSubmission.organisation_id == actor.organisation_id,
                           ProfessionalSubmission.is_synthetic == actor.is_synthetic))
    if not row or not submission:
        raise HTTPException(404, "Request or response submission was not found.")
    if row.response_submission_id and row.response_submission_id != submission.id:
        raise HTTPException(409, "This request already has a linked response.")
    if not row.response_submission_id:
        row.response_submission_id, row.responded_at = submission.id, now()
    result = request_view(row)
    audit(db, actor, "professional_requests.respond", "professional_evidence_request", row.id)
    db.commit()
    return result
