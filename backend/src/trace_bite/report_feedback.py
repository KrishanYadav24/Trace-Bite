"""Build redacted, immutable report revisions from saved investigation reasoning."""

from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from trace_bite.persistence.models import investigation as i
from trace_bite.recommendations import recommendations


def ranking_difference(previous, current):
    old_result = previous.result_snapshot if previous else {"hypotheses": []}
    new_result = current.result_snapshot
    old = {row["key"]: row for row in old_result["hypotheses"]}
    new = {row["key"]: row for row in new_result["hypotheses"]}
    prior_manifest = previous.registry_manifest if previous else {}
    new_ids = set(current.registry_manifest["evidence_versions"]) - set(prior_manifest.get("evidence_versions", {}))
    removed = set(prior_manifest.get("evidence_versions", {})) - set(current.registry_manifest["evidence_versions"])

    def contributing(row):
        return set(row["supporting_evidence_ids"]) | set(row["contradictory_evidence_ids"])

    competing_changes = {}
    for key, row in new.items():
        before = old.get(key)
        direct = contributing(row) & new_ids
        if direct and (before is None or before["evidence_groups"] != row["evidence_groups"]):
            competing_changes.setdefault(row["dimension"], set()).update(direct)
    changes = []
    for key in sorted(old.keys() | new.keys()):
        before, after = old.get(key), new.get(key)
        first, last = before["rank"] if before else None, after["rank"] if after else None
        direct = (contributing(after) & new_ids) if after else set()
        withdrawn = (contributing(before) & removed) if before else set()
        block_changes = {}
        relative = set()
        if first is None:
            movement = "added"
        elif last is None:
            movement = "removed"
        else:
            movement = "rose" if last < first else "fell" if last > first else "unchanged"
        if after and before:
            for group in sorted(before["evidence_groups"].keys() | after["evidence_groups"].keys()):
                old_score, new_score = before["evidence_groups"].get(group, 0), after["evidence_groups"].get(group, 0)
                if new_score != old_score:
                    block_changes[group] = {"before": old_score, "after": new_score}
            if movement in {"rose", "fell"} and not block_changes:
                relative = competing_changes.get(after["dimension"], set()) - direct
        if direct and (block_changes or movement == "added"):
            rationale = "New attributed evidence changed a scoring block for this candidate."
        elif relative:
            rationale = "Its own scoring blocks are unchanged; new evidence changed competing candidates."
        elif withdrawn:
            rationale = "Previously attributed evidence is no longer in the active reviewed snapshot."
        elif direct:
            rationale = "New evidence was attributed, but dependency grouping or competing scores limited the effect."
        elif movement == "unchanged":
            rationale = "The newly reviewed evidence did not change this candidate's rank."
        else:
            rationale = "The candidate pool or relative evidence changed without a direct new version attribution."
        changes.append({
            "hypothesis_key": key, "hypothesis_id": (after or before)["id"],
            "before_rank": first, "after_rank": last, "movement": movement,
            "scoring_block_changes": block_changes,
            "direct_new_evidence_version_ids": sorted(direct),
            "removed_evidence_version_ids": sorted(withdrawn),
            "competing_new_evidence_version_ids": sorted(relative),
            "reason": rationale,
        })
    return {
        "previous_run_id": str(previous.id) if previous else None, "current_run_id": str(current.id),
        "previous_leading_source_key": old_result.get("leading_source_key"),
        "current_leading_source_key": new_result.get("leading_source_key"),
        "new_evidence_version_ids": sorted(new_ids), "removed_evidence_version_ids": sorted(removed),
        "hypothesis_changes": changes,
        "model_version_unchanged": previous is None or previous.algorithm_version == current.algorithm_version,
    }


def safe_report_heading(candidate, statistics):
    if candidate["kind"] == "pathogen":
        return candidate["description"]
    fields = {
        "shared_batch": ("batch_id", "batch"), "ingredient": ("ingredient_id", "ingredient"),
        "supplier": ("supplier_id", "supplier"), "food": ("food_id", "food"),
        "restaurant": ("branch_id", "restaurant"), "preparation": ("branch_id", "restaurant"),
        "storage": ("branch_id", "restaurant"), "cross_contamination": ("branch_id", "restaurant"),
    }
    label = candidate["kind"].replace("_", " ").capitalize()
    if candidate["kind"] in fields:
        identifier, title = fields[candidate["kind"]]
        target = candidate["target"].get(identifier)
        match = next((row[title] for row in statistics.get("supply_chain", ())
                      if target and row.get(identifier) == target), None)
        if match:
            return f"{label}: {match}"
    return f"{label} candidate · {candidate['id'][:8]}"


def report_snapshot(run, difference, root, version):
    result = run.result_snapshot
    statistics = result.get("report_statistics", {})
    hypotheses = [{
        "id": candidate["id"], "label": safe_report_heading(candidate, statistics),
        "dimension": candidate["dimension"], "rank": candidate["rank"], "support_level": candidate["support_level"],
        "relative_evidence_points": candidate["relative_evidence_points"],
        "supporting_evidence_count": len(candidate["supporting_evidence_ids"]),
        "contradictory_evidence_count": len(candidate["contradictory_evidence_ids"]),
        "supporting_evidence_ids": candidate["supporting_evidence_ids"],
        "contradictory_evidence_ids": candidate["contradictory_evidence_ids"],
        "missing_evidence": candidate["missing_evidence"],
        "explanation": candidate["explanation"],
        "scientific_reference_ids": candidate["scientific_reference_ids"],
        "registry_target_ids": {key: value for key, value in candidate["target"].items()
                                if key.endswith("_id") and value is not None},
    } for candidate in result["hypotheses"]]
    actions = recommendations(result)
    return {
        "audience": "simulated_academic_authority",
        "label": "Foodborne Outbreak Investigator · simulated academic investigation",
        "schema_version": 2,
        "investigation_id": str(root.id), "report_version": version,
        "synthetic": root.is_synthetic, "run_id": str(run.id),
        "investigation_status": root.status,
        "run_number": run.run_number,
        "model_version": result["model_version"], "catalog_version": result["catalog_version"],
        "outcome": result["outcome"], "affected_case_groups": result["affected_case_groups"],
        "candidate_cluster_count": result["candidate_cluster_count"], "hypotheses": hypotheses,
        "statistics": statistics,
        "model_assumptions": result["assumptions"], "ranking_unstable": result["ranking_unstable"],
        "comparison_study": {key: value for key, value in (result.get("verified_comparison") or {}).items()
                             if key not in {"case_definition", "population", "exposure_definition"}},
        "evidence_gaps": result.get("evidence_gaps", []),
        "recommendations": actions, "scientific_references": result["scientific_references"],
        "rank_changes": [
            {"hypothesis_id": row["hypothesis_id"], "movement": row["movement"],
             "before_rank": row["before_rank"], "after_rank": row["after_rank"],
             "new_evidence_count": len(row["direct_new_evidence_version_ids"]),
             "reason": row["reason"]}
            for row in difference["hypothesis_changes"]
        ] if difference else [],
        "has_previous_version": difference is not None and difference["previous_run_id"] is not None,
        "limitations": [
            "Relative evidence scores are ordinal and uncalibrated.",
            "A suspected source or compatibility finding does not determine causation or responsibility.",
            "Recommendations are for review within the academic simulation.",
        ],
    }


def create_report_version(db, root, actor, run, *, difference=None):
    """Caller locks the investigation. Each distinct run can produce one report version."""
    parent = db.scalar(select(i.GovernmentReport).where(i.GovernmentReport.investigation_id == root.id)
                       .order_by(i.GovernmentReport.recorded_at).limit(1))
    if parent is None:
        parent = i.GovernmentReport(id=uuid4(), investigation_id=root.id, title="Academic investigation report",
                                    is_synthetic=root.is_synthetic)
        db.add(parent)
        db.flush()
    existing = db.scalar(select(i.ReportVersion).where(i.ReportVersion.report_id == parent.id,
                                                      i.ReportVersion.run_id == run.id).limit(1))
    if existing:
        return existing, True
    latest = db.scalar(select(i.ReportVersion).where(i.ReportVersion.report_id == parent.id)
                       .order_by(i.ReportVersion.version.desc()).limit(1))
    if latest and db.scalar(select(i.AnalysisRun.run_number).where(i.AnalysisRun.id == latest.run_id)) > run.run_number:
        raise HTTPException(409, "A newer run already has a report version.")
    row = i.ReportVersion(
        id=uuid4(), investigation_id=root.id, report_id=parent.id, run_id=run.id,
        predecessor_id=latest.id if latest else None, version=latest.version + 1 if latest else 1,
        authored_by=actor.user_id, is_synthetic=root.is_synthetic,
        snapshot=report_snapshot(run, difference, root, latest.version + 1 if latest else 1),
    )
    db.add(row)
    db.flush()
    db.add_all(i.RecommendedAction(
        run_id=run.id, priority=action["priority"], objective=action["action"],
        kind=action["kind"], rationale=action["reason"], feasibility=action["feasibility"],
        is_synthetic=root.is_synthetic,
    ) for action in row.snapshot["recommendations"])
    return row, False


def report_summary(db, version, include_snapshot=False):
    review = db.get(i.ReportReview, version.id)
    return {
        "id": version.id, "report_id": version.report_id, "run_id": version.run_id,
        "version": version.version, "predecessor_id": version.predecessor_id,
        "review": review.decision if review else "draft",
        **({"snapshot": version.snapshot} if include_snapshot else {}),
    }
