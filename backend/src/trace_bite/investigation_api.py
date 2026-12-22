from dataclasses import asdict
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from trace_bite.api import Input
from trace_bite.evidence_integration import EvidenceSnapshot, ScopeTooLarge, evidence_query
from trace_bite.outbreak_analysis import (
    ClusterConfig, comparison_study, descriptive, detect, exposure_intervals, historical_comparison, patient_profiles,
)
from trace_bite.persistence.models import evidence as e, investigation as i
from trace_bite.security import Database, Principal, audit, now, require_role
from trace_bite.supply_graph import SupplyGraph, possible_pathways
from trace_bite.output_statistics import investigation_statistics

router = APIRouter(prefix="/api/v1/investigations", tags=["Investigations"])
Analyst = Annotated[Principal, Depends(require_role("investigator", "reviewer"))]
Reason = Annotated[str, Field(min_length=1, max_length=1200)]


class OpenInvestigation(Input):
    title: str = Field(min_length=1, max_length=160)
    case_definition: Reason


class FindingReview(Input):
    expected_revision: int = Field(ge=0)
    decision: Literal["retain_uncertainty", "resolved", "link_candidate"]
    choice_id: UUID | None = None
    reason: Reason

    @model_validator(mode="after")
    def correct_shape(self):
        if (self.decision == "link_candidate") != (self.choice_id is not None):
            raise ValueError("Select an identity only for a candidate link.")
        return self


class DuplicateReview(Input):
    expected_revision: int = Field(ge=0)
    decision: Literal["merge", "separate", "defer"]
    keep_case_id: UUID | None = None
    reason: Reason

    @model_validator(mode="after")
    def correct_shape(self):
        if (self.decision == "merge") != (self.keep_case_id is not None):
            raise ValueError("Select the retained case when confirming a duplicate.")
        return self


class RelationshipInput(Input):
    from_version_id: UUID
    to_version_id: UUID
    relationship: Literal["supports", "contradicts", "context"]
    reason: Reason


class AttachEvidence(Input):
    evidence_version_id: UUID
    reason: Reason


class IntakeWindow(Input):
    start: AwareDatetime
    end: AwareDatetime
    reason: Reason


class StudyInput(Input):
    evidence_version_id: UUID
    design: Literal["cohort", "case_control"]
    population: Reason
    case_definition: Reason
    exposure_definition: Reason
    exposed_ill: int = Field(ge=0, le=1_000_000)
    exposed_well: int = Field(ge=0, le=1_000_000)
    unexposed_ill: int = Field(ge=0, le=1_000_000)
    unexposed_well: int = Field(ge=0, le=1_000_000)
    complete: bool


class BaselineInput(Input):
    evidence_version_id: UUID
    window_end: AwareDatetime
    coverage_start: AwareDatetime
    window_days: int = Field(ge=1, le=30)
    prior_windows: int = Field(ge=3, le=12)


class AnalysisInput(Input):
    as_of: AwareDatetime | None = None
    window_hours: int = Field(default=72, ge=1, le=720)
    radius_km: float = Field(default=5, gt=0, le=250)
    symptom_similarity: float = Field(default=0.35, gt=0, le=1)
    min_members: int = Field(default=3, ge=2, le=40)
    lookback_days: int = Field(default=30, ge=1, le=180)
    study_id: UUID | None = None
    baseline: BaselineInput | None = None


def assignment(actor):
    return (i.InvestigationAssignment.user_id == actor.user_id,
            i.InvestigationAssignment.role_code.in_(actor.roles), i.Investigation.is_synthetic == actor.is_synthetic)


def get_investigation(db, actor, identifier, *, lock=False):
    assigned = select(i.InvestigationAssignment.investigation_id).where(*assignment(actor))
    query = select(i.Investigation).where(i.Investigation.id == identifier, i.Investigation.id.in_(assigned))
    row = db.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise HTTPException(404, "Investigation was not found.")
    return row


def summary(row):
    return {"id": row.id, "title": row.title, "status": row.status, "case_definition": row.case_definition}


def snapshot(db, row, cutoff=None, lookback_days=30, excluded_versions=()):
    timestamp = now()
    if cutoff and cutoff > timestamp:
        raise HTTPException(422, "Select a snapshot time at or before now.")
    try:
        return EvidenceSnapshot(db, row, cutoff or timestamp, lookback_days=lookback_days, excluded_versions=excluded_versions)
    except ScopeTooLarge as error:
        raise HTTPException(422, str(error)) from error


def log_read(db, actor, target, action):
    audit(db, actor, action, "investigation", target.id)
    db.commit()


@router.get("")
def assigned_investigations(db: Database, actor: Analyst):
    rows = db.scalars(select(i.Investigation).where(
        i.Investigation.id.in_(select(i.InvestigationAssignment.investigation_id).where(*assignment(actor))),
    ).order_by(i.Investigation.recorded_at.desc()).limit(100))
    return {"items": [summary(row) for row in rows]}


@router.post("", status_code=201)
def open_investigation(data: OpenInvestigation, db: Database, actor: Analyst):
    root = i.Investigation(id=uuid4(), **data.model_dump(), status="candidate", is_synthetic=actor.is_synthetic)
    db.add(root)
    db.flush()
    role = "investigator" if "investigator" in actor.roles else "reviewer"
    db.add(i.InvestigationAssignment(investigation_id=root.id, user_id=actor.user_id,
                                     role_code=role, is_synthetic=actor.is_synthetic))
    result = summary(root)
    log_read(db, actor, root, "investigation.create")
    return result


@router.get("/intake")
def synthetic_intake(db: Database, actor: Analyst, kind: Literal["complaint", "hospital", "laboratory"] | None = None):
    if not actor.is_synthetic or "investigator" not in actor.roles:
        raise HTTPException(403, "The synthetic intake queue is unavailable to this role.")
    conditions = [e.Evidence.is_synthetic.is_(True), e.EvidenceSource.is_synthetic.is_(True),
                  e.EvidenceSource.kind.in_(("complaint", "hospital", "laboratory"))]
    if kind:
        conditions.append(e.EvidenceSource.kind == kind)
    newest = (select(e.EvidenceVersion.id).distinct(e.EvidenceVersion.evidence_id)
              .order_by(e.EvidenceVersion.evidence_id, e.EvidenceVersion.version.desc()))
    recent = db.execute(
        select(e.EvidenceVersion.id, e.Evidence.case_id, e.EvidenceSource.kind, e.EvidenceSource.recorded_at,
               e.EvidenceVersion.verification)
        .join(e.Evidence, e.Evidence.id == e.EvidenceVersion.evidence_id)
        .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
        .where(*conditions, e.EvidenceVersion.id.in_(newest), e.EvidenceVersion.verification != "rejected")
        .order_by(e.EvidenceSource.recorded_at.desc()).limit(100)
    ).all()
    audit(db, actor, "investigation.read_synthetic_intake", "user", actor.user_id)
    db.commit()
    return {"items": [dict(row._mapping) for row in recent]}


@router.post("/{investigation_id}/evidence-links", status_code=201)
def link_intake(investigation_id: UUID, data: AttachEvidence, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    scoped = evidence_query(root, now()).where(e.EvidenceVersion.id == data.evidence_version_id)
    permitted = db.execute(scoped).first()
    if not permitted and actor.is_synthetic and "investigator" in actor.roles:
        permitted = db.execute(
            select(e.EvidenceVersion.id).join(e.Evidence, e.Evidence.id == e.EvidenceVersion.evidence_id)
            .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
            .where(e.EvidenceVersion.id == data.evidence_version_id, e.Evidence.is_synthetic.is_(True),
                   e.EvidenceSource.is_synthetic.is_(True), e.EvidenceVersion.verification != "rejected",
                   e.EvidenceSource.kind.in_(("complaint", "hospital", "laboratory")))
        ).first()
    if not permitted:
        raise HTTPException(404, "Evidence version was not found in the authorized scope.")
    db.execute(insert(i.InvestigationEvidence).values(
        investigation_id=root.id, evidence_version_id=data.evidence_version_id, linked_by=actor.user_id,
        reason=data.reason, is_synthetic=root.is_synthetic,
    ).on_conflict_do_nothing(index_elements=["investigation_id", "evidence_version_id"]))
    log_read(db, actor, root, "investigation.link_evidence")
    return {"evidence_version_id": data.evidence_version_id}


@router.post("/{investigation_id}/intake-window", status_code=201)
def link_intake_window(investigation_id: UUID, data: IntakeWindow, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    if not actor.is_synthetic or "investigator" not in actor.roles:
        raise HTTPException(403, "The synthetic intake queue is unavailable to this role.")
    if not data.start <= data.end <= now() or data.end - data.start > timedelta(days=31):
        raise HTTPException(422, "Choose a past reporting window of at most 31 days.")
    latest = (select(e.EvidenceVersion.id).distinct(e.EvidenceVersion.evidence_id)
              .order_by(e.EvidenceVersion.evidence_id, e.EvidenceVersion.version.desc()))
    ids = list(db.scalars(select(e.EvidenceVersion.id)
                         .join(e.Evidence, e.Evidence.id == e.EvidenceVersion.evidence_id)
                         .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
                         .where(e.Evidence.is_synthetic.is_(True), e.EvidenceSource.is_synthetic.is_(True),
                                e.EvidenceSource.kind.in_(("complaint", "hospital")),
                                e.EvidenceSource.recorded_at.between(data.start, data.end),
                                e.EvidenceVersion.id.in_(latest), e.EvidenceVersion.verification != "rejected")
                         .order_by(e.EvidenceVersion.id).limit(251)))
    if len(ids) > 250:
        raise HTTPException(422, "More than 250 intake records match. Use a shorter reporting window.")
    if ids:
        db.execute(insert(i.InvestigationEvidence).values([
            {"investigation_id": root.id, "evidence_version_id": key, "reason": data.reason,
             "linked_by": actor.user_id, "is_synthetic": True} for key in ids
        ]).on_conflict_do_nothing(index_elements=["investigation_id", "evidence_version_id"]))
    log_read(db, actor, root, "investigation.link_intake_window")
    return {"matched_count": len(ids)}


@router.get("/{investigation_id}/integration")
def integrated(investigation_id: UUID, db: Database, actor: Analyst, as_of: AwareDatetime | None = None):
    root = get_investigation(db, actor, investigation_id)
    result = snapshot(db, root, as_of).view()
    log_read(db, actor, root, "investigation.read_integration")
    return {**result, "investigation": summary(root)}


@router.get("/{investigation_id}/evidence")
def retrieve(investigation_id: UUID, db: Database, actor: Analyst,
             source: Literal["complaint", "hospital", "laboratory", "inspection", "registry", "simulated_feedback"] | None = None,
             case_id: UUID | None = None, evidence_id: UUID | None = None, version_id: UUID | None = None,
             submitted_from: AwareDatetime | None = None, submitted_to: AwareDatetime | None = None,
             limit: Annotated[int, Query(ge=1, le=100)] = 30, offset: Annotated[int, Query(ge=0, le=1800)] = 0):
    if submitted_from and submitted_to and submitted_to < submitted_from:
        raise HTTPException(422, "The submission date range is reversed.")
    root = get_investigation(db, actor, investigation_id)
    scope = snapshot(db, root)
    query = evidence_query(root, scope.cutoff)
    if source:
        query = query.where(e.EvidenceSource.kind == source)
    if case_id:
        query = query.where((e.Evidence.case_id == case_id) | e.EvidenceVersion.id.in_(
            select(e.TestResult.evidence_version_id).join(e.LaboratorySample, e.LaboratorySample.id == e.TestResult.sample_id)
            .where(e.LaboratorySample.case_id == case_id),
        ))
    if evidence_id:
        query = query.where(e.Evidence.id == evidence_id)
    if version_id:
        query = query.where(e.EvidenceVersion.id == version_id)
    if submitted_from:
        query = query.where(e.EvidenceSource.recorded_at >= submitted_from)
    if submitted_to:
        query = query.where(e.EvidenceSource.recorded_at <= submitted_to)
    rows = db.execute(query.order_by(e.EvidenceSource.recorded_at.desc(), e.EvidenceVersion.id).offset(offset).limit(limit + 1)).all()
    if (evidence_id or version_id) and not rows and offset == 0:
        raise HTTPException(404, "Evidence was not found.")
    log_read(db, actor, root, "investigation.read_evidence")
    return {"items": [scope.history[version.id] for _, version, _, _ in rows[:limit]], "has_more": len(rows) > limit}


@router.post("/{investigation_id}/findings/{finding_id}/review", status_code=201)
def review_finding(investigation_id: UUID, finding_id: UUID, data: FindingReview, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    row = snapshot(db, root).findings.get(str(finding_id))
    if not row:
        raise HTTPException(404, "Finding was not found.")
    revision = row["review"]["revision"] if row["review"] else 0
    if revision != data.expected_revision:
        raise HTTPException(409, "This finding changed. Reload before reviewing.")
    if data.choice_id and str(data.choice_id) not in {choice["id"] for choice in row["choices"]}:
        raise HTTPException(422, "Choose an identity already listed for this finding.")
    db.add(i.IntegrationReview(investigation_id=root.id, finding_key=str(finding_id), revision=revision + 1,
                               reviewed_by=actor.user_id, **data.model_dump(exclude={"expected_revision"}),
                               is_synthetic=root.is_synthetic))
    log_read(db, actor, root, "investigation.review_finding")
    return {"id": finding_id, "revision": revision + 1}


@router.post("/{investigation_id}/duplicates/{candidate_id}/review", status_code=201)
def review_duplicate(investigation_id: UUID, candidate_id: UUID, data: DuplicateReview, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    scope = snapshot(db, root)
    row = next((entry for entry in scope.duplicate_candidates if entry["id"] == str(candidate_id)), None)
    if not row:
        raise HTTPException(404, "Duplicate candidate was not found.")
    first, second = [UUID(identifier) for identifier in row["case_ids"]]
    if data.keep_case_id and data.keep_case_id not in {first, second}:
        raise HTTPException(422, "Select one of the candidate cases.")
    if data.decision == "merge":
        groups = [{str(case)} for case in (first, second)]
        for index, case_id in enumerate((str(first), str(second))):
            groups[index] = next((set(members) for members in scope.groups.values() if case_id in members), {case_id})
        if any(pair["decision"] == "separate" and (
            pair["case_ids"][0] in groups[0] and pair["case_ids"][1] in groups[1] or
            pair["case_ids"][1] in groups[0] and pair["case_ids"][0] in groups[1]
        ) for pair in scope.duplicate_candidates):
            raise HTTPException(409, "This merge conflicts with a reviewed distinct-case decision.")
    db.execute(insert(e.DuplicateCaseMatch).values(
        id=uuid4(), case_a_id=first, case_b_id=second, is_synthetic=root.is_synthetic,
        rationale="Investigators reviewed an explainable candidate comparison.",
    ).on_conflict_do_nothing(index_elements=["case_a_id", "case_b_id"]))
    match = db.scalar(select(e.DuplicateCaseMatch).where(e.DuplicateCaseMatch.case_a_id == first,
                                                         e.DuplicateCaseMatch.case_b_id == second).with_for_update())
    revision = db.scalar(select(func.max(e.DuplicateDecision.revision)).where(e.DuplicateDecision.match_id == match.id)) or 0
    if revision != data.expected_revision:
        raise HTTPException(409, "This candidate changed. Reload before reviewing.")
    keep = ("a" if data.keep_case_id == first else "b") if data.decision == "merge" else None
    db.add(e.DuplicateDecision(match_id=match.id, revision=revision + 1, reviewed_by=actor.user_id,
                               reason=data.reason, decision=data.decision, keep_side=keep, is_synthetic=root.is_synthetic))
    log_read(db, actor, root, "investigation.review_duplicate")
    return {"id": candidate_id, "revision": revision + 1}


@router.post("/{investigation_id}/evidence-relationships", status_code=201)
def relate(investigation_id: UUID, data: RelationshipInput, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    scope = snapshot(db, root)
    if not {data.from_version_id, data.to_version_id} <= scope.history.keys():
        raise HTTPException(404, "An evidence version was not found.")
    if data.from_version_id == data.to_version_id:
        raise HTTPException(422, "Select two different evidence versions.")
    db.execute(insert(i.EvidenceRelationship).values(
        id=uuid4(), investigation_id=root.id, **data.model_dump(), attributed_by=actor.user_id,
        is_synthetic=root.is_synthetic,
    ).on_conflict_do_nothing(index_elements=["investigation_id", "from_version_id", "to_version_id", "relationship"]))
    log_read(db, actor, root, "investigation.relate_evidence")
    return {"relationship": data.relationship}


def documented(scope, version_id):
    evidence = scope.history.get(version_id)
    if not evidence or evidence["verification"] != "verified" or evidence["source"]["kind"] == "complaint":
        raise HTTPException(422, "Select verified evidence in the investigation for the comparison documentation.")


@router.post("/{investigation_id}/studies", status_code=201)
def register_study(investigation_id: UUID, data: StudyInput, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    documented(snapshot(db, root), data.evidence_version_id)
    row = i.ComparisonStudy(id=uuid4(), investigation_id=root.id, recorded_by=actor.user_id,
                            is_synthetic=root.is_synthetic, **data.model_dump())
    db.add(row)
    study_id = row.id
    log_read(db, actor, root, "investigation.record_study")
    return {"id": study_id}


@router.post("/{investigation_id}/analysis")
def analyze(investigation_id: UUID, data: AnalysisInput, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    scope = snapshot(db, root, data.as_of, data.lookback_days)
    config = ClusterConfig(data.window_hours, data.radius_km, data.symptom_similarity, data.min_members)
    patients = patient_profiles(scope)
    clusters = detect(patients, config)
    study = None
    if data.study_id:
        row = db.scalar(select(i.ComparisonStudy).where(i.ComparisonStudy.id == data.study_id,
                                                        i.ComparisonStudy.investigation_id == root.id,
                                                        i.ComparisonStudy.recorded_at <= scope.cutoff))
        if not row:
            raise HTTPException(404, "Study was not found.")
        documented(scope, row.evidence_version_id)
        study = {column.name: getattr(row, column.name) for column in i.ComparisonStudy.__table__.columns}
    baseline = data.baseline
    if baseline:
        documented(scope, baseline.evidence_version_id)
        if not baseline.coverage_start < baseline.window_end <= scope.cutoff:
            raise HTTPException(422, "Reporting coverage and analysis window are inconsistent.")
    result = {
        "investigation": summary(root), "cutoff": scope.cutoff, "configuration": asdict(config), **clusters,
        "timing": exposure_intervals(patients), "descriptive": descriptive(patients),
        "output_statistics": investigation_statistics(scope, patients),
        "study": comparison_study(study), "baseline": historical_comparison(
            patients, baseline.window_end, baseline.window_days, baseline.prior_windows, baseline.coverage_start,
        ) if baseline else {"state": "unavailable", "reason": "No comparable reporting coverage was specified."},
        "potential_pathways": possible_pathways(scope, clusters), "findings": list(scope.findings.values()),
        "graph": SupplyGraph().from_snapshot(scope).view(),
    }
    log_read(db, actor, root, "investigation.analyze_candidates")
    return result


@router.get("/{investigation_id}/trace")
def trace(investigation_id: UUID, db: Database, actor: Analyst, case_id: UUID | None = None,
          batch_id: UUID | None = None, as_of: AwareDatetime | None = None):
    if bool(case_id) == bool(batch_id):
        raise HTTPException(422, "Choose one case for backward tracing or one batch for forward tracing.")
    root = get_investigation(db, actor, investigation_id)
    scope = snapshot(db, root, as_of)
    network = SupplyGraph().from_snapshot(scope)
    if case_id:
        canonical = next((key for key, values in scope.groups.items() if str(case_id) in values), None)
        if not canonical:
            raise HTTPException(404, "Case was not found.")
        result = {"direction": "backward", **network.view("individual:" + canonical)}
    else:
        seed = "batch:" + str(batch_id)
        if seed not in network.graph:
            raise HTTPException(404, "The batch was not observed in this investigation.")
        distribution = scope.registry.forward(batch_id)
        if distribution:
            network.add_forward(distribution)
        result = {"direction": "forward", "distribution": distribution, **network.view(seed, direction="forward")}
    log_read(db, actor, root, "investigation.trace")
    return result


@router.get("/{investigation_id}/graph")
def filtered_graph(investigation_id: UUID, db: Database, actor: Analyst, restaurant_id: UUID | None = None,
                   supplier_id: UUID | None = None, ingredient_id: UUID | None = None,
                   start: AwareDatetime | None = None, end: AwareDatetime | None = None):
    root = get_investigation(db, actor, investigation_id)
    scope = snapshot(db, root)
    if start and end and start > end:
        raise HTTPException(422, "Start must precede end.")
    meals = []
    for meal in scope.exposures:
        branch = meal["branch_details"] or {}
        if restaurant_id and branch.get("restaurant_id") != str(restaurant_id):
            continue
        timing = meal["timing"]
        if start and (not timing["end"] or timing["end"] < start):
            continue
        if end and (not timing["start"] or timing["start"] > end):
            continue
        components = [item for recipe in meal["recipes"] for item in recipe["ingredients"]]
        if ingredient_id or supplier_id:
            if not any((not ingredient_id or item["id"] == str(ingredient_id)) and
                       (not supplier_id or any(link["supplier_id"] == str(supplier_id)
                        for link in item["supplier_links"] + item["deliveries"])) for item in components):
                continue
        meals.append(meal)
    result = SupplyGraph().from_snapshot(scope, meals).view()
    log_read(db, actor, root, "investigation.graph_filters")
    return result
