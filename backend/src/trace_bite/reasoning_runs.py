"""Freeze attributed inputs and store the result as a reproducible investigation revision."""

from hashlib import sha256
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from trace_bite.hypothesis_engine import rank
from trace_bite.investigation_api import documented, snapshot
from trace_bite.knowledge import get_retriever
from trace_bite.outbreak_analysis import ClusterConfig, comparison_study, detect, exposure_intervals, patient_profiles
from trace_bite.output_statistics import investigation_statistics
from trace_bite.persistence.models import investigation as i, registry as r


def referenced_study(db, root, scope, study_id):
    if not study_id:
        return None
    study = db.scalar(select(i.ComparisonStudy).where(
        i.ComparisonStudy.id == study_id, i.ComparisonStudy.investigation_id == root.id,
        i.ComparisonStudy.recorded_at <= scope.cutoff,
    ))
    if not study:
        raise HTTPException(404, "Study was not found.")
    documented(scope, study.evidence_version_id)
    result = comparison_study({column.name: getattr(study, column.name) for column in i.ComparisonStudy.__table__.columns})
    return {**result, "exposure_definition": study.exposure_definition} if result["state"] == "computed" else None


def inspection_context(db, scope):
    branches = {UUID(meal["branch"]["id"]) for meal in scope.exposures if meal["branch"]["id"]}
    dated = {}
    for meal in scope.exposures:
        if meal["branch"]["id"] and meal["timing"]["start"]:
            dated.setdefault(meal["branch"]["id"], []).append(meal["timing"]["start"])
    reviewed = {}
    for record in db.scalars(select(r.BranchAssessment).where(
        r.BranchAssessment.branch_id.in_(branches), r.BranchAssessment.recorded_at <= scope.cutoff,
        r.BranchAssessment.verification == "verified", r.BranchAssessment.kind.in_(("inspection", "preparation", "storage", "hygiene")),
    )):
        branch = str(record.branch_id)
        if any(abs((instant - record.observed_at).days) <= scope.lookback_days for instant in dated.get(branch, ())):
            reviewed.setdefault(branch, []).append(str(record.id))
    return {branch: sorted(ids) for branch, ids in sorted(reviewed.items())}


def save_run(db, root, actor, *, analysis_time=None, study_id=None, lookback_days=30):
    """Caller serializes changes on the investigation and owns the transaction."""
    withheld = db.scalars(select(i.InvestigationFeedback.submitted_version_id).where(
        i.InvestigationFeedback.investigation_id == root.id, i.InvestigationFeedback.state != "accepted",
    )).all()
    scope = snapshot(db, root, analysis_time, lookback_days, excluded_versions=withheld)
    patients = patient_profiles(scope)
    clusters = detect(patients, ClusterConfig())
    timing = exposure_intervals(patients)
    catalog = get_retriever(keyword_only=True).corpus
    study = referenced_study(db, root, scope, study_id)
    inspections = inspection_context(db, scope)
    evidence = {str(version_id): scope.history[version_id]["verification"] for version_id in sorted(scope.current)}
    result = rank(
        root.id, patients, scope.lab_results, evidence, sorted(scope.findings.values(), key=lambda row: row["id"]),
        inspections, catalog, timing, clusters, study,
    )
    references = sorted({key for row in result["hypotheses"] for key in row["scientific_reference_ids"]})
    result.update(
        catalog_version=catalog.version,
        scientific_references=catalog.cite(references),
        affected_case_groups=sum(row["affected"] for row in patients.values()),
        screened_case_groups=len(patients),
        candidate_cluster_count=len(clusters["clusters"]),
        report_statistics=investigation_statistics(scope, patients),
        verified_comparison=study,
        evidence_gaps=[{"id": item["id"], "code": item["code"], "evidence_version_ids": item["evidence_version_ids"]}
                       for item in sorted(scope.findings.values(), key=lambda value: value["id"])
                       if not item["review"] or item["review"]["decision"] == "retain_uncertainty"],
    )
    manifest = {
        "case_groups": scope.groups,
        "evidence_versions": evidence,
        "inspection_ids_by_branch": inspections,
        "finding_reviews": {key: detail["review"] for key, detail in sorted(scope.findings.items()) if detail["review"]},
        "exposure_version_links": [
            [meal["id"], meal["branch"]["id"], meal["food"]["id"], [recipe["id"] for recipe in meal["recipes"]]]
            for meal in scope.exposures
        ],
    }
    options = {"lookback_days": lookback_days, "study_id": str(study_id) if study_id else None}
    structured = jsonable_encoder(result)
    fingerprint = sha256(json.dumps(
        {"manifest": manifest, "configuration": options, "result": structured}, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()
    existing = db.scalar(select(i.AnalysisRun).where(
        i.AnalysisRun.investigation_id == root.id, i.AnalysisRun.input_fingerprint == fingerprint,
    ))
    if existing:
        return existing, True
    db.execute(insert(i.CatalogRelease).values(id=uuid4(), version=catalog.version, is_synthetic=False)
               .on_conflict_do_nothing(index_elements=["version"]))
    catalog_id = db.scalar(select(i.CatalogRelease.id).where(i.CatalogRelease.version == catalog.version))
    run_number = (db.scalar(select(func.max(i.AnalysisRun.run_number)).where(i.AnalysisRun.investigation_id == root.id)) or 0) + 1
    row = i.AnalysisRun(
        id=uuid4(), investigation_id=root.id, run_number=run_number, catalog_release_id=catalog_id,
        algorithm_version=result["model_version"], configuration=options, registry_manifest=manifest,
        input_fingerprint=fingerprint, result_snapshot=structured, outcome=result["outcome"], is_synthetic=root.is_synthetic,
    )
    db.add(row)
    db.flush()
    members = db.scalars(select(i.InvestigationCase.id).where(
        i.InvestigationCase.investigation_id == root.id, i.InvestigationCase.recorded_at <= scope.cutoff,
    ).distinct(i.InvestigationCase.case_id).order_by(i.InvestigationCase.case_id, i.InvestigationCase.revision.desc())).all()
    for member in members:
        db.add(i.RunCase(run_id=row.id, membership_id=member, investigation_id=root.id, is_synthetic=root.is_synthetic))
    if evidence:
        db.execute(insert(i.InvestigationEvidence).values([
            {"investigation_id": root.id, "evidence_version_id": UUID(key), "linked_by": actor.user_id,
             "reason": "Pin scope-authorized evidence to the analysis snapshot.", "is_synthetic": root.is_synthetic}
            for key in evidence
        ]).on_conflict_do_nothing(index_elements=["investigation_id", "evidence_version_id"]))
        db.execute(insert(i.RunEvidence), [
            dict(run_id=row.id, investigation_id=root.id, evidence_version_id=UUID(key), is_synthetic=root.is_synthetic)
            for key in evidence
        ])
    for candidate in structured["hypotheses"]:
        candidate_id = UUID(candidate["id"])
        target = candidate["target"]
        db.execute(insert(i.Hypothesis).values(
            id=candidate_id, investigation_id=root.id, kind=candidate["kind"], statement=candidate["description"],
            **{key: UUID(target[key]) if target.get(key) else None for key in ("ingredient_id", "batch_id", "branch_id")},
            is_synthetic=root.is_synthetic,
        ).on_conflict_do_nothing(index_elements=["id"]))
        db.execute(insert(i.HypothesisRanking).values(
            run_id=row.id, hypothesis_id=candidate_id, investigation_id=root.id, rank=candidate["rank"],
            posterior=None, rationale=candidate["explanation"], is_synthetic=root.is_synthetic,
        ))
        supporting, contrary = set(candidate["supporting_evidence_ids"]), set(candidate["contradictory_evidence_ids"])
        for key in (supporting | contrary) & evidence.keys():
            state = "context" if key in supporting and key in contrary else "support" if key in supporting else "contradict"
            related = [item for item in candidate["signals"] if key in item["evidence_ids"]]
            db.add(i.HypothesisEvidence(
                run_id=row.id, hypothesis_id=candidate_id, evidence_version_id=UUID(key), direction=state,
                evidence_group=", ".join(sorted({item["group"] for item in related})),
                rationale=" ".join(dict.fromkeys(item["reason"] for item in related)),
                is_synthetic=root.is_synthetic,
            ))
    db.flush()
    return row, False


def run_view(row):
    return {"id": row.id, "investigation_id": row.investigation_id, "number": row.run_number,
            "created_at": row.recorded_at, "configuration": row.configuration, "result": row.result_snapshot}
