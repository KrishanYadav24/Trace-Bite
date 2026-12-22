import json
from datetime import timedelta
from hmac import compare_digest, digest as hmac_digest
from secrets import token_urlsafe
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Header, HTTPException, Request, Response, UploadFile
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert

from trace_bite.api import Input
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.persistence.models.runtime import Advisory, ComplaintFollowUp, ComplaintSession, ComplaintTracking
from trace_bite.security import Database, Principal, audit, digest, now, require_origin, require_role, validate_csrf
from trace_bite.uploads import store_upload

router = APIRouter(prefix="/api/v1", tags=["Complaints"])
INTAKE_COOKIE = "tb_intake"
RECEIPT_COOKIE = "tb_receipt"
Investigator = Annotated[Principal, Depends(require_role("investigator", "reviewer"))]
Reviewer = Annotated[Principal, Depends(require_role("reviewer"))]
Short = Annotated[str, Field(max_length=200)]


class Approximation(Input):
    precision: Literal["instant", "hour", "day", "range", "unknown"] = "unknown"
    start: AwareDatetime | None = None
    end: AwareDatetime | None = None
    timezone: Annotated[str, Field(max_length=64)] | None = None

    @model_validator(mode="after")
    def check_bounds(self):
        if self.precision == "unknown":
            if self.start or self.end:
                raise ValueError("Unknown time cannot have bounds.")
        elif self.start is None:
            raise ValueError("Provide a start time.")
        elif self.precision == "instant":
            if self.end is not None and self.start != self.end:
                raise ValueError("An exact time cannot have an interval.")
            self.end = self.start
        elif self.precision in {"hour", "day"} and self.end is None:
            self.end = self.start + (timedelta(hours=1) if self.precision == "hour" else timedelta(days=1))
        elif not self.end or self.start >= self.end:
            raise ValueError("The time interval must have a later end.")
        return self


class CoarseLocation(Input):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class SuggestionInput(Input):
    q: Annotated[str, Field(max_length=100)] = ""
    position: CoarseLocation | None = None


class Exposure(Input):
    food_text: Short | None = None
    source_type: Literal["registered_restaurant", "unregistered_restaurant", "street_vendor", "home", "canteen", "delivery", "other", "unknown"] = "unknown"
    branch_id: UUID | None = None
    establishment_text: Short | None = None
    exposure_area: Short | None = None
    consumed: Approximation = Field(default_factory=Approximation)

    @model_validator(mode="after")
    def confirmed_branch(self):
        if self.source_type == "registered_restaurant" and self.branch_id is None:
            raise ValueError("Confirm a registered restaurant or choose manual entry.")
        if self.branch_id and self.source_type not in {"registered_restaurant", "canteen", "delivery"}:
            raise ValueError("The confirmed restaurant does not match this source type.")
        return self


class ComplaintInput(Input):
    symptoms: list[Literal["vomiting", "diarrhoea", "stomach pain", "nausea", "fever", "other"]] | None = Field(default=None, max_length=6)
    onset: Approximation = Field(default_factory=Approximation)
    exposures: list[Exposure] = Field(default_factory=list, max_length=10)
    others_ill: Literal["yes", "no", "unknown"] = "unknown"
    others_count: int | None = Field(default=None, ge=1, le=10000)
    additional_info: Annotated[str, Field(max_length=1500)] | None = None
    location_consent: Literal["granted", "denied"] | None = None
    device_hint: CoarseLocation | None = None

    @model_validator(mode="after")
    def consent_and_count(self):
        if self.device_hint and self.location_consent != "granted":
            raise ValueError("Device location requires explicit consent.")
        if self.others_count and self.others_ill != "yes":
            raise ValueError("A count is allowed only if others became ill.")
        return self


class TrackingInput(Input):
    complaint_id: UUID
    receipt_secret: str = Field(min_length=32, max_length=96)


class FollowUpInput(Input):
    investigation_id: UUID
    prompt: str = Field(min_length=1, max_length=500)


class FollowUpAnswer(Input):
    answer: str = Field(min_length=1, max_length=1000)


class AdvisoryInput(Input):
    title: str = Field(min_length=1, max_length=160)
    summary: str = Field(min_length=1, max_length=1000)
    source_url: str = Field(max_length=500)
    valid_to: AwareDatetime | None = None


def client_limit(request, label, limit):
    request.app.state.throttle.check((label, request.client.host if request.client else ""), limit=limit)


def create_session(request, response, db, cookie, complaint_id=None):
    previous = request.cookies.get(cookie)
    prior = db.get(ComplaintSession, digest(previous)) if previous else None
    if prior:
        db.delete(prior)
    secret, csrf = token_urlsafe(32), token_urlsafe(24)
    ttl = 3600 if complaint_id else 1800
    db.add(ComplaintSession(token_digest=digest(secret), csrf_token=csrf, complaint_id=complaint_id, expires_at=now() + timedelta(seconds=ttl)))
    db.commit()
    response.set_cookie(cookie, secret, max_age=ttl, httponly=True, samesite="lax",
                        secure=request.app.state.settings.secure_cookies, path="/api/v1")
    return csrf


def session_for(request, db, cookie, complaint_id=None, *, check_csrf=False):
    secret = request.cookies.get(cookie)
    row = db.get(ComplaintSession, digest(secret)) if secret else None
    if not row or row.expires_at <= now():
        raise HTTPException(401, "Open a complaint session to continue.")
    if row.complaint_id != complaint_id:
        raise HTTPException(404, "Complaint was not found.")
    if check_csrf:
        validate_csrf(request, row.csrf_token)
    return row, secret


@router.post("/complaint-intake-sessions", status_code=201)
def intake_session(request: Request, response: Response, db: Database):
    require_origin(request)
    client_limit(request, "complaint-intake", 18)
    return {"csrf_token": create_session(request, response, db, INTAKE_COOKIE)}


@router.post("/complaint-suggestions")
def suggest(data: SuggestionInput, request: Request, db: Database):
    session_for(request, db, INTAKE_COOKIE, check_csrf=True)
    client_limit(request, "complaint-suggest", 60)
    if len(data.q) < 2 and not data.position:
        return {"branches": [], "foods": []}
    branch_query = (
        select(r.Branch.id, r.Branch.name, r.Branch.address).join(r.Restaurant, r.Restaurant.id == r.Branch.restaurant_id)
        .join(r.Organisation, r.Organisation.id == r.Restaurant.organisation_id)
        .where(r.Branch.retired_at.is_(None), r.Organisation.retired_at.is_(None), r.Organisation.provisional.is_(False))
    )
    pattern = "%" + data.q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    if len(data.q) >= 2:
        branch_query = branch_query.where(or_(r.Branch.name.ilike(pattern), r.Branch.address.ilike(pattern)))
    if data.position:
        latitude, longitude = round(data.position.latitude, 2), round(data.position.longitude, 2)
        longitude_delta = func.least(func.abs(r.Branch.longitude - longitude), 360 - func.abs(r.Branch.longitude - longitude))
        distance = func.abs(r.Branch.latitude - latitude) + longitude_delta
        branch_query = branch_query.where(distance <= 0.35).order_by(distance)
    branches = [dict(row) for row in db.execute(branch_query.order_by(r.Branch.name).limit(8)).mappings()]
    foods = []
    if len(data.q) >= 2:
        foods = list(db.scalars(select(r.FoodItem.name).join(r.Branch).join(r.Restaurant).join(r.Organisation)
                                .where(r.FoodItem.name.ilike(pattern), r.Branch.retired_at.is_(None),
                                       r.Organisation.retired_at.is_(None), r.Organisation.provisional.is_(False))
                                .distinct().order_by(r.FoodItem.name).limit(8)))
    return {"branches": branches, "foods": foods}


def field(db, version, path, raw, synthetic, state=None):
    state = state or ("missing" if raw is None else "known")
    db.add(e.FieldProvenance(
        evidence_version_id=version, field_path=path, locator_kind="json_pointer", locator=path,
        raw_value=raw, normalized_value=raw if state == "known" else None,
        value_state=state, transform_version="complaint-form-v1", is_synthetic=synthetic,
    ))


def duplicate_candidates(db, evidence_id, case_id, exposure, symptoms, synthetic):
    if not (exposure.branch_id and exposure.consumed.start and symptoms):
        return
    query = (
        select(e.Evidence.case_id).join(e.EvidenceVersion).join(e.FoodExposure)
        .join(e.SymptomObservation, e.SymptomObservation.evidence_version_id == e.EvidenceVersion.id)
        .join(e.Symptom, e.Symptom.id == e.SymptomObservation.symptom_id)
        .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
        .where(e.Evidence.id != evidence_id, e.Evidence.case_id.is_not(None), e.EvidenceSource.kind == "complaint",
               e.Evidence.is_synthetic == synthetic, e.FoodExposure.branch_id == exposure.branch_id,
               e.FoodExposure.consumed_start.between(exposure.consumed.start - timedelta(hours=2),
                                                     exposure.consumed.start + timedelta(hours=2)),
               e.SymptomObservation.presence == "present", e.Symptom.name.in_(symptoms))
        .distinct().limit(10)
    )
    for other in db.scalars(query):
        first, second = sorted((case_id, other))
        db.execute(insert(e.DuplicateCaseMatch).values(
            id=uuid4(), case_a_id=first, case_b_id=second, is_synthetic=synthetic,
            rationale="Reported meal timing, branch and symptoms overlap. Review before linking cases.",
        ).on_conflict_do_nothing(index_elements=["case_a_id", "case_b_id"]))


def create_complaint(db, data, payload, synthetic):
    person = e.Person(id=uuid4(), pseudonym=f"TB-{token_urlsafe(14)}", is_synthetic=synthetic)
    db.add(person)
    db.flush()
    case = e.Case(person_id=person.id, status="symptomatic" if data.symptoms else "unknown", is_synthetic=synthetic)
    source = e.EvidenceSource(kind="complaint", raw_payload={"is_synthetic": synthetic, **payload},
                              media_type="application/json", is_synthetic=synthetic)
    db.add_all([case, source])
    db.flush()
    evidence = e.Evidence(source_id=source.id, case_id=case.id, category="exposure", is_synthetic=synthetic)
    complaint = e.Complaint(source_id=source.id, case_id=case.id, others_ill=data.others_ill,
                            status="received", is_synthetic=synthetic)
    db.add_all([evidence, complaint])
    db.flush()
    version = e.EvidenceVersion(evidence_id=evidence.id, version=1, reason="Anonymous intake",
                                verification="unverified", is_synthetic=synthetic)
    db.add(version)
    db.flush()
    for path in ("symptoms", "onset", "others_ill", "others_count", "additional_info"):
        value = payload.get(path)
        state = "unknown" if path == "onset" and data.onset.precision == "unknown" else None
        field(db, version.id, "/" + path, value, synthetic, state)
    for symptom in set(data.symptoms or []):
        db.execute(insert(e.Symptom).values(id=uuid4(), name=symptom, is_synthetic=synthetic)
                   .on_conflict_do_nothing(index_elements=["name"]))
        symptom_id = db.scalar(select(e.Symptom.id).where(e.Symptom.name == symptom))
        db.add(e.SymptomObservation(
            evidence_version_id=version.id, symptom_id=symptom_id, presence="present",
            onset_start=data.onset.start, onset_end=data.onset.end, precision=data.onset.precision,
            reported_timezone=data.onset.timezone, is_synthetic=synthetic,
        ))
    for position, exposure in enumerate(data.exposures or [Exposure()]):
        branch = exposure.branch_id
        if branch and not db.scalar(select(r.Branch.id).join(r.Restaurant).join(r.Organisation).where(
            r.Branch.id == branch, r.Branch.retired_at.is_(None), r.Organisation.retired_at.is_(None),
            r.Organisation.provisional.is_(False),
        )):
            raise HTTPException(422, "Confirm a currently registered establishment or use manual entry.")
        venue = "registered_restaurant" if branch else "other" if exposure.source_type in {"delivery", "canteen"} else exposure.source_type
        db.add(e.FoodExposure(
            evidence_version_id=version.id, branch_id=branch, venue_kind=venue,
            reported_food=exposure.food_text, exposure_area=exposure.exposure_area,
            consumed_start=exposure.consumed.start, consumed_end=exposure.consumed.end,
            precision=exposure.consumed.precision, reported_timezone=exposure.consumed.timezone, is_synthetic=synthetic,
        ))
        field(db, version.id, f"/exposures/{position}", exposure.model_dump(mode="json"), synthetic)
        duplicate_candidates(db, evidence.id, case.id, exposure, data.symptoms, synthetic)
    if data.location_consent:
        consent = e.Consent(id=uuid4(), complaint_id=complaint.id, purpose="approximate_device_location",
                            decision=data.location_consent, notice_version="complaint-location-v1", is_synthetic=synthetic)
        db.add(consent)
        db.flush()
        if data.device_hint:
            db.add(e.DeviceLocation(consent_id=consent.id, observed_at=now(),
                                    latitude=round(data.device_hint.latitude, 2), longitude=round(data.device_hint.longitude, 2),
                                    is_synthetic=synthetic))
    return complaint.id


def receipt_secret(intake_secret, complaint_id):
    return hmac_digest(intake_secret.encode(), ("trace-bite/complaint/" + str(complaint_id)).encode(), "sha256").hex()


@router.post("/complaints", status_code=201)
def submit_complaint(data: ComplaintInput, request: Request, db: Database,
                     idempotency_key: Annotated[UUID, Header()]):
    session, intake_secret = session_for(request, db, INTAKE_COOKIE, check_csrf=True)
    client_limit(request, "complaint-submit", 18)
    snapshot = data.model_dump(mode="json", exclude={"device_hint"})
    payload_signature = digest(json.dumps({**snapshot, "device_hint": (
        [round(data.device_hint.latitude, 2), round(data.device_hint.longitude, 2)] if data.device_hint else None
    )}, sort_keys=True, separators=(",", ":")))
    # Serialize writes and replays for this short-lived intake session.
    db.execute(select(ComplaintSession.token_digest).where(ComplaintSession.token_digest == session.token_digest).with_for_update()).one()
    prior = db.scalar(select(ComplaintTracking).where(ComplaintTracking.intake_digest == session.token_digest,
                                                     ComplaintTracking.idempotency_key == idempotency_key))
    if prior:
        if prior.payload_digest != payload_signature:
            raise HTTPException(409, "This retry key already belongs to a different submission.")
        complaint_id = prior.complaint_id
    else:
        synthetic = request.app.state.settings.environment == "development"
        complaint_id = create_complaint(db, data, snapshot, synthetic)
        db.add(ComplaintTracking(complaint_id=complaint_id, intake_digest=session.token_digest,
                                 idempotency_key=idempotency_key, payload_digest=payload_signature,
                                 secret_digest=digest(receipt_secret(intake_secret, complaint_id)), is_synthetic=synthetic))
        db.commit()
    return {"complaint_id": complaint_id, "receipt_secret": receipt_secret(intake_secret, complaint_id), "status": "received"}


@router.post("/complaint-receipt-sessions")
def redeem(data: TrackingInput, request: Request, response: Response, db: Database):
    require_origin(request)
    client_limit(request, "complaint-receipt", 18)
    row = db.get(ComplaintTracking, data.complaint_id)
    supplied = digest(data.receipt_secret)
    matched = compare_digest(supplied, row.secret_digest if row else "0" * 64)
    if not matched:
        raise HTTPException(404, "The complaint reference and receipt could not be verified.")
    return {"complaint_id": data.complaint_id,
            "csrf_token": create_session(request, response, db, RECEIPT_COOKIE, data.complaint_id)}


@router.get("/complaints/{complaint_id}")
def own_complaint(complaint_id: UUID, request: Request, db: Database):
    session, _ = session_for(request, db, RECEIPT_COOKIE, complaint_id)
    complaint = db.get(e.Complaint, complaint_id)
    source = db.get(e.EvidenceSource, complaint.source_id)
    pending = list(db.scalars(select(ComplaintFollowUp).where(ComplaintFollowUp.complaint_id == complaint_id)
                              .order_by(ComplaintFollowUp.recorded_at).limit(30)))
    return {"id": complaint.id, "status": complaint.status, "received_at": source.recorded_at,
            "submitted": source.raw_payload, "csrf_token": session.csrf_token,
            "followups": [{"id": row.id, "prompt": row.prompt, "answer": row.answer} for row in pending]}


@router.post("/complaints/{complaint_id}/receipt-upload", status_code=201)
async def receipt_upload(complaint_id: UUID, request: Request, db: Database, file: Annotated[UploadFile, File()]):
    session_for(request, db, RECEIPT_COOKIE, complaint_id, check_csrf=True)
    row = db.scalar(select(ComplaintTracking).where(ComplaintTracking.complaint_id == complaint_id).with_for_update())
    if row.upload_id:
        raise HTTPException(409, "A receipt is already attached.")
    document = await store_upload(db, request.app.state.settings, file, "complaint")
    row.upload_id = document.id
    db.commit()
    return {"status": "attached"}


@router.post("/complaints/{complaint_id}/follow-ups", status_code=201)
def ask_followup(complaint_id: UUID, data: FollowUpInput, db: Database, actor: Investigator):
    allowed = db.scalar(select(e.Complaint.id).join(i.InvestigationCase, i.InvestigationCase.case_id == e.Complaint.case_id)
                        .join(i.InvestigationAssignment, i.InvestigationAssignment.investigation_id == i.InvestigationCase.investigation_id)
                        .where(e.Complaint.id == complaint_id, i.InvestigationCase.investigation_id == data.investigation_id,
                               i.InvestigationAssignment.user_id == actor.user_id).limit(1))
    if not allowed:
        raise HTTPException(404, "Complaint was not found in this investigation.")
    row = ComplaintFollowUp(id=uuid4(), complaint_id=complaint_id, **data.model_dump(), created_by=actor.user_id,
                            is_synthetic=actor.is_synthetic)
    db.add(row)
    audit(db, actor, "complaint.followup", "complaint_followup", row.id)
    db.commit()
    return {"id": row.id}


@router.post("/complaints/{complaint_id}/follow-ups/{followup_id}/responses", status_code=201)
def answer_followup(complaint_id: UUID, followup_id: UUID, data: FollowUpAnswer, request: Request, db: Database):
    session_for(request, db, RECEIPT_COOKIE, complaint_id, check_csrf=True)
    row = db.scalar(select(ComplaintFollowUp).where(ComplaintFollowUp.id == followup_id,
                                                   ComplaintFollowUp.complaint_id == complaint_id).with_for_update())
    if not row:
        raise HTTPException(404, "Follow-up was not found.")
    if row.answer is not None:
        raise HTTPException(409, "This follow-up was already answered.")
    row.answer, row.answered_at = data.answer, now()
    db.commit()
    return {"id": followup_id, "status": "answered"}


@router.get("/advisories")
def published_advisories(db: Database):
    timestamp = now()
    active = db.scalars(select(Advisory).where(Advisory.is_synthetic.is_(False), Advisory.withdrawn_at.is_(None),
                                             Advisory.valid_from <= timestamp,
                                             or_(Advisory.valid_to.is_(None), Advisory.valid_to > timestamp))
                        .order_by(Advisory.valid_from.desc()).limit(20))
    return {"items": [{"title": row.title, "summary": row.summary, "source_url": row.source_url} for row in active]}


@router.post("/advisories", status_code=201)
def publish(data: AdvisoryInput, db: Database, actor: Reviewer):
    try:
        url = urlsplit(data.source_url)
        allowed = any(url.hostname == domain or (url.hostname or "").endswith("." + domain)
                      for domain in ("who.int", "cdc.gov", "fda.gov", "fssai.gov.in", "mohfw.gov.in", "icmr.gov.in"))
    except ValueError:
        allowed = False
    if not allowed or url.scheme != "https" or url.username or url.password:
        raise HTTPException(422, "Use an HTTPS public health authority reference.")
    timestamp = now()
    if data.valid_to and data.valid_to <= timestamp:
        raise HTTPException(422, "Advisory end time must be in the future.")
    row = Advisory(id=uuid4(), **data.model_dump(), valid_from=timestamp, published_by=actor.user_id,
                   is_synthetic=actor.is_synthetic)
    db.add(row)
    audit(db, actor, "advisory.publish", "advisory", row.id)
    db.commit()
    return {"id": row.id}
