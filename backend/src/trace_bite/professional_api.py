import json
import os
from datetime import timedelta
from hashlib import sha256
from secrets import compare_digest
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from trace_bite.api import Input
from trace_bite.extraction import HOSPITAL_FIELDS, LAB_FIELDS, MINIMUM, candidates, isolated_extract, structured, timestamp
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.persistence.models.runtime import PrivateUpload, ProfessionalDraft, ProfessionalSubmission
from trace_bite.security import Database, Principal, audit, digest, now, require_role

router = APIRouter(prefix="/api/v1", tags=["Professional evidence"])
Kind = Literal["hospital", "laboratory"]
Professional = Annotated[Principal, Depends(require_role("hospital_representative", "laboratory_representative", "investigator", "reviewer"))]
Institution = Annotated[Principal, Depends(require_role("hospital_representative", "laboratory_representative"))]
Reviewer = Annotated[Principal, Depends(require_role("investigator", "reviewer"))]


class Metadata(Input):
    external_submission_id: str | None = Field(default=None, max_length=160)
    investigation_id: UUID | None = None


class Structured(Input):
    metadata: Metadata = Field(default_factory=Metadata)
    fields: dict = Field(max_length=80)


class FileSubmission(Input):
    upload_id: UUID
    metadata: Metadata = Field(default_factory=Metadata)


class Review(Input):
    expected_version: int = Field(ge=1)
    decision: Literal["accept", "return"]
    reason: str = Field(min_length=1, max_length=1000)
    acknowledged_unknowns: bool = False


class Correction(Input):
    expected_version: int = Field(ge=1)
    field_updates: dict = Field(min_length=1, max_length=40)
    reason: str = Field(min_length=1, max_length=1000)


def role_for(kind):
    return kind + "_representative"


def can_review(actor):
    return "investigator" in actor.roles or "reviewer" in actor.roles


def scope(actor):
    if can_review(actor):
        # The fixture triage grant is limited to synthetic academic evidence.
        if actor.is_synthetic:
            return ProfessionalSubmission.is_synthetic.is_(True)
        return ProfessionalSubmission.organisation_id == actor.organisation_id
    return ProfessionalSubmission.organisation_id == actor.organisation_id


def require_synthetic(actor, kind):
    if not actor.is_synthetic or not actor.organisation_id or role_for(kind) not in actor.roles:
        raise HTTPException(403, "Use an authorised synthetic account for this type of report.")


def submission_view(row):
    return {"id": row.id, "kind": row.kind, "state": row.state, "received_at": row.recorded_at,
            "evidence_id": row.evidence_id}


def latest(db, submission_id):
    return db.scalar(select(ProfessionalDraft).where(ProfessionalDraft.submission_id == submission_id)
                     .order_by(ProfessionalDraft.version.desc()).limit(1))


def scoped_submission(db, actor, submission_id, *, lock=False):
    query = select(ProfessionalSubmission).where(ProfessionalSubmission.id == submission_id, scope(actor))
    row = db.scalar(query.with_for_update() if lock else query)
    if not row:
        raise HTTPException(404, "Submission was not found.")
    return row


def lodge(db, *, kind, org, actor, metadata, raw, saved, fingerprint, extracted):
    db.execute(select(r.Organisation.id).where(r.Organisation.id == org).with_for_update()).one()
    prior = db.scalar(select(ProfessionalSubmission).where(
        ProfessionalSubmission.organisation_id == org, ProfessionalSubmission.kind == kind,
        ProfessionalSubmission.payload_digest == fingerprint,
    ))
    if prior:
        return {**submission_view(prior), "duplicate": True}
    if metadata.investigation_id and kind == "laboratory" and extracted["fields"]["investigation_id"] is None:
        value = str(metadata.investigation_id)
        extracted["fields"]["investigation_id"] = value
        extracted["locators"]["investigation_id"] = [{"kind": "manual_note", "locator": "submission metadata", "raw": value}]
    reference = metadata.external_submission_id or extracted["fields"]["report_ref"]
    if reference and db.scalar(select(e.EvidenceSource.id).where(
        e.EvidenceSource.organisation_id == org, e.EvidenceSource.external_ref == reference
    )):
        raise HTTPException(409, "This reference already exists. Submit corrections on the original acknowledgement.")
    source = e.EvidenceSource(
        organisation_id=org, organisation_kind=kind, submitted_by=actor.user_id if actor else None,
        kind=kind, external_ref=reference, raw_payload=raw,
        private_object_key=saved.storage_key if saved else None,
        media_type=saved.media_type if saved else "application/json", is_synthetic=True,
    )
    db.add(source)
    db.flush()
    row = ProfessionalSubmission(organisation_id=org, source_id=source.id, kind=kind, payload_digest=fingerprint,
                                 state="needs_review", is_synthetic=True)
    db.add(row)
    db.flush()
    db.add(ProfessionalDraft(submission_id=row.id, version=1, actor_id=actor.user_id if actor else None,
                             reason="Deterministic extraction", is_synthetic=True, **extracted))
    if actor:
        audit(db, actor, "professional.received", "professional_submission", row.id)
    result = submission_view(row)
    db.commit()
    return {**result, "duplicate": False}


def lodge_structured(db, data, kind, org, actor=None):
    raw = {"is_synthetic": True, **data.model_dump(mode="json")}
    canonical = json.dumps(raw, sort_keys=True, separators=(",", ":"))
    try:
        extracted = structured(kind, raw)
    except ValueError as failure:
        raise HTTPException(422, "Use a single valid structured report.") from failure
    return lodge(db, kind=kind, org=org, actor=actor, metadata=data.metadata, raw=raw, saved=None,
                 fingerprint=digest(canonical), extracted=extracted)


@router.post("/hospital-submissions", status_code=202)
def submit_hospital(data: Structured | FileSubmission, db: Database, actor: Institution, request: Request):
    return submit(data, db, actor, request, "hospital")


@router.post("/laboratory-submissions", status_code=202)
def submit_laboratory(data: Structured | FileSubmission, db: Database, actor: Institution, request: Request):
    return submit(data, db, actor, request, "laboratory")


def submit(data, db, actor, request, kind):
    require_synthetic(actor, kind)
    request.app.state.throttle.check(("professional-submission", actor.user_id), limit=20)
    if isinstance(data, Structured):
        return lodge_structured(db, data, kind, actor.organisation_id, actor)
    saved = db.scalar(select(PrivateUpload).where(
        PrivateUpload.id == data.upload_id, PrivateUpload.organisation_id == actor.organisation_id,
        PrivateUpload.purpose == kind,
    ))
    if not saved:
        raise HTTPException(404, "Staged document was not found.")
    try:
        content = (request.app.state.settings.private_directory / saved.storage_key).read_bytes()
    except OSError as failure:
        raise HTTPException(409, "The private file is unavailable. Stage it again.") from failure
    if len(content) != saved.size_bytes or len(content) > request.app.state.settings.max_upload_size:
        raise HTTPException(409, "The staged document did not pass integrity checks.")
    extracted = isolated_extract(kind, saved.media_type, content)
    return lodge(db, kind=kind, org=actor.organisation_id, actor=actor, metadata=data.metadata,
                 raw=None, saved=saved, fingerprint=sha256(content).hexdigest(), extracted=extracted)


@router.post("/sandbox/hospital-submissions", status_code=202)
def simulated_hospital(data: Structured, db: Database, request: Request):
    configured = os.environ.get("TRACE_BITE_MOCK_HOSPITAL_TOKEN", "")
    code = os.environ.get("TRACE_BITE_MOCK_HOSPITAL_ORG", "")
    if len(configured) < 32 or not code:
        raise HTTPException(503, "The simulated hospital client is not configured.")
    supplied = request.headers.get("authorization", "")
    if not compare_digest(supplied.encode(), ("Bearer " + configured).encode()):
        raise HTTPException(401, "The sandbox credential is invalid.", headers={"WWW-Authenticate": "Bearer"})
    request.app.state.throttle.check(("sandbox-hospital", code), limit=30)
    org = db.scalar(select(r.Organisation.id).where(
        r.Organisation.code == code, r.Organisation.kind == "hospital",
        r.Organisation.is_synthetic.is_(True), r.Organisation.retired_at.is_(None),
    ))
    if not org:
        raise HTTPException(403, "The sandbox organisation is unavailable.")
    if not data.metadata.external_submission_id:
        raise HTTPException(422, "Supply a stable sandbox submission reference in metadata.")
    return lodge_structured(db, data, "hospital", org)


@router.get("/submissions")
def submission_history(db: Database, actor: Professional, kind: Kind | None = None):
    query = select(ProfessionalSubmission).where(scope(actor))
    if kind:
        query = query.where(ProfessionalSubmission.kind == kind)
    return {"items": [submission_view(row) for row in db.scalars(query.order_by(ProfessionalSubmission.recorded_at.desc()).limit(100))]}


@router.get("/submissions/{submission_id}")
def submission_detail(submission_id: UUID, db: Database, actor: Professional):
    row = scoped_submission(db, actor, submission_id)
    draft = latest(db, row.id)
    original = db.get(e.EvidenceSource, row.source_id)
    evidence_version_id = db.scalar(select(e.EvidenceVersion.id).where(
        e.EvidenceVersion.evidence_id == row.evidence_id,
    ).order_by(e.EvidenceVersion.version.desc()).limit(1)) if row.evidence_id else None
    audit(db, actor, "professional.read_extraction", "professional_submission", row.id)
    result = {**submission_view(row), "version": draft.version, "fields": draft.fields,
              "flags": draft.flags, "locators": draft.locators, "reason": draft.reason,
              "has_original_file": original.private_object_key is not None,
              "evidence_version_id": evidence_version_id}
    db.commit()
    return result


@router.get("/submissions/{submission_id}/original")
def original_document(submission_id: UUID, request: Request, db: Database, actor: Professional):
    row = scoped_submission(db, actor, submission_id)
    source = db.get(e.EvidenceSource, row.source_id)
    if not source.private_object_key:
        raise HTTPException(404, "There is no uploaded document.")
    path = request.app.state.settings.private_directory / source.private_object_key
    if not path.is_file():
        raise HTTPException(404, "The original is unavailable.")
    audit(db, actor, "professional.download_original", "professional_submission", row.id)
    db.commit()
    suffix = {"application/pdf": "pdf", "text/csv": "csv", "application/json": "json", "text/plain": "txt"}[source.media_type]
    return FileResponse(path, media_type="application/octet-stream", filename=f"submission-{submission_id}.{suffix}")


def require_mutable(db, actor, submission_id, expected):
    row = scoped_submission(db, actor, submission_id, lock=True)
    previous = latest(db, row.id)
    if row.state == "accepted" or previous.version != expected:
        raise HTTPException(409, "This submission has changed. Reload its latest version.")
    return row, previous


@router.post("/submissions/{submission_id}/corrections", status_code=201)
def correct(submission_id: UUID, data: Correction, db: Database, actor: Professional):
    row, previous = require_mutable(db, actor, submission_id, data.expected_version)
    definitions = HOSPITAL_FIELDS if row.kind == "hospital" else LAB_FIELDS
    if not set(data.field_updates) <= definitions.keys():
        raise HTTPException(422, "Use fields from this report's extraction preview.")
    fields = {**previous.fields, **data.field_updates}
    flags = [flag for flag in previous.flags if flag["field"] not in data.field_updates]
    updated = candidates(row.kind, [(name, value, {"kind": "manual_note", "locator": "human correction"})
                                   for name, value in data.field_updates.items()])
    locators = dict(previous.locators)
    for field in data.field_updates:
        fields[field] = updated["fields"][field]
        locators[field] = [*locators.get(field, []), *updated["locators"][field]]
    flags.extend(updated["flags"])
    draft = ProfessionalDraft(submission_id=row.id, version=previous.version + 1, actor_id=actor.user_id,
                              fields=fields, flags=flags, locators=locators, reason=data.reason, is_synthetic=True)
    row.state = "needs_review"
    db.add(draft)
    audit(db, actor, "professional.correct", "professional_submission", row.id)
    db.commit()
    return {"id": submission_id, "version": draft.version, "state": row.state}


def clinical_episode(db, row, fields):
    patient_ref = fields.get("patient_ref")
    pseudonym = "TB-H-" + digest(f"{row.organisation_id}/{patient_ref or row.id}")[:34]
    db.execute(insert(e.Person).values(id=uuid4(), pseudonym=pseudonym, is_synthetic=True)
               .on_conflict_do_nothing(index_elements=["pseudonym"]))
    person_id = db.scalar(select(e.Person.id).where(e.Person.pseudonym == pseudonym))
    incident = e.Case(person_id=person_id, status="symptomatic" if fields.get("symptoms") else "unknown", is_synthetic=True)
    db.add(incident)
    db.flush()
    return incident.id


def hospital_facts(db, row, version, fields, case_id):
    db.add(e.HospitalReport(source_id=row.source_id, case_id=case_id, reported_at=timestamp(fields["report_date"]),
                            suspected_diagnosis=fields["suspected_diagnosis"], is_synthetic=True))
    onset = timestamp(fields["onset"])
    date_only = isinstance(fields["onset"], str) and len(fields["onset"]) == 10
    for label in fields["symptoms"] or []:
        db.execute(insert(e.Symptom).values(id=uuid4(), name=label, is_synthetic=True)
                   .on_conflict_do_nothing(index_elements=["name"]))
        symptom_id = db.scalar(select(e.Symptom.id).where(e.Symptom.name == label))
        db.add(e.SymptomObservation(
            evidence_version_id=version.id, symptom_id=symptom_id, presence="present", onset_start=onset,
            onset_end=onset + timedelta(days=1) if onset and date_only else onset,
            precision=("day" if date_only else "instant") if onset else "unknown", is_synthetic=True,
        ))
    for item in fields["food_exposures"] or []:
        label = item if isinstance(item, str) else item.get("food_text") or item.get("food")
        area = item.get("exposure_area") if isinstance(item, dict) else None
        when = timestamp(item.get("consumed")) if isinstance(item, dict) else None
        db.add(e.FoodExposure(evidence_version_id=version.id, venue_kind="unknown",
                              reported_food=label[:200] if isinstance(label, str) else None,
                              exposure_area=area[:200] if isinstance(area, str) else None, consumed_start=when,
                              consumed_end=when, precision="instant" if when else "unknown", is_synthetic=True))


def laboratory_facts(db, row, version, fields):
    report = e.LaboratoryReport(source_id=row.source_id, reported_at=timestamp(fields["report_date"]), is_synthetic=True)
    db.add(report)
    db.flush()
    if not fields["sample_id"] or not fields["sample_type"]:
        return
    db.execute(select(r.Organisation.id).where(r.Organisation.id == row.organisation_id).with_for_update())
    sample = db.scalar(select(e.LaboratorySample).where(e.LaboratorySample.organisation_id == row.organisation_id,
                                                       e.LaboratorySample.sample_ref == fields["sample_id"]))
    branch = db.get(r.Branch, UUID(fields["branch_id"])) if fields["branch_id"] else None
    batch = db.get(r.ProductBatch, UUID(fields["batch_id"])) if fields["batch_id"] else None
    if not sample:
        sample = e.LaboratorySample(
            organisation_id=row.organisation_id, sample_ref=fields["sample_id"], kind=fields["sample_type"],
            origin=fields["collection_location"], branch_id=branch.id if branch else None, batch_id=batch.id if batch else None,
            collected_at=timestamp(fields["collection_date"]), is_synthetic=True,
        )
        db.add(sample)
        db.flush()
    result = e.TestResult(report_id=report.id, sample_id=sample.id, evidence_version_id=version.id, test_ref="reported-result",
                          method=fields["methodology"], organism=fields["organism"], outcome=fields["outcome"] or "unknown",
                          is_synthetic=True)
    old_results = db.scalars(select(e.TestResult).where(e.TestResult.sample_id == sample.id,
                                                       e.TestResult.outcome.in_(["positive", "negative"]))).all()
    db.add(result)
    for old in old_results:
        if {old.outcome, result.outcome} == {"positive", "negative"} and old.organism == result.organism:
            db.add(e.EvidenceIssue(evidence_version_id=version.id, other_version_id=old.evidence_version_id,
                                   code="contradiction", detail="Attributed laboratory findings disagree for the same sample.",
                                   is_synthetic=True))


def accept_report(db, actor, row, draft, review):
    fields = draft.fields
    unavailable = []
    if row.kind == "laboratory":
        for field, table in (("branch_id", r.Branch), ("batch_id", r.ProductBatch), ("ingredient_id", r.Ingredient)):
            if fields[field] and not db.get(table, UUID(fields[field])):
                unavailable.append(field)
    if not review.acknowledged_unknowns and (draft.flags or unavailable or any(fields[name] is None for name in MINIMUM[row.kind])):
        raise HTTPException(422, "Acknowledge uncertain or missing fields before accepting, or return for correction.")
    case_id = clinical_episode(db, row, fields) if row.kind == "hospital" else None
    evidence = e.Evidence(source_id=row.source_id, case_id=case_id, category="clinical" if case_id else "laboratory",
                          is_synthetic=True)
    db.add(evidence)
    db.flush()
    version = e.EvidenceVersion(evidence_id=evidence.id, version=1, verification="verified",
                                reviewed_by=actor.user_id, reason=review.reason, is_synthetic=True)
    db.add(version)
    db.flush()
    for name, value in fields.items():
        inputs = draft.locators.get(name) or [{"kind": "manual_note", "locator": "field absent", "raw": None}]
        used = set()
        for location in inputs:
            pair = (location["kind"], location["locator"])
            if pair in used:
                continue
            used.add(pair)
            db.add(e.FieldProvenance(
                evidence_version_id=version.id, field_path="/" + name, locator_kind=pair[0], locator=pair[1],
                value_state="known" if value is not None else "unknown" if name in draft.locators else "missing",
                raw_value=location["raw"], normalized_value=value, transform_version="professional-v1", is_synthetic=True,
            ))
    for name in unavailable:
        db.add(e.EvidenceIssue(evidence_version_id=version.id, code="unresolved_reference",
                               detail=f"Reviewed {name} could not be linked.", is_synthetic=True))
    if row.kind == "hospital":
        hospital_facts(db, row, version, fields, case_id)
    else:
        laboratory_facts(db, row, version, fields)
        if fields["investigation_id"]:
            investigation_id = UUID(fields["investigation_id"])
            assigned = db.scalar(select(i.InvestigationAssignment.investigation_id).where(
                i.InvestigationAssignment.investigation_id == investigation_id,
                i.InvestigationAssignment.user_id == actor.user_id,
            ).limit(1))
            if assigned:
                db.add(i.InvestigationEvidence(investigation_id=investigation_id, evidence_version_id=version.id,
                                               linked_by=actor.user_id, reason=review.reason, is_synthetic=True))
            else:
                db.add(e.EvidenceIssue(evidence_version_id=version.id, code="unresolved_reference",
                                       detail="Investigation reference requires a scoped reviewer.", is_synthetic=True))
    row.evidence_id = evidence.id
    row.state = "accepted"
    db.flush()


@router.post("/submissions/{submission_id}/review")
def review_submission(submission_id: UUID, data: Review, db: Database, actor: Reviewer):
    row, previous = require_mutable(db, actor, submission_id, data.expected_version)
    if data.decision == "accept":
        accept_report(db, actor, row, previous, data)
    else:
        row.state = "returned"
    db.add(ProfessionalDraft(submission_id=row.id, version=previous.version + 1, actor_id=actor.user_id,
                             fields=previous.fields, flags=previous.flags, locators=previous.locators,
                             reason=data.reason, is_synthetic=True))
    audit(db, actor, "professional." + data.decision, "professional_submission", row.id)
    result = submission_view(row)
    db.commit()
    return result
