"""Scoped, parameterized read model for evidence integration and reconstruction."""

from collections import defaultdict
from itertools import combinations
from uuid import UUID, NAMESPACE_URL, uuid5

from sqlalchemy import and_, or_, select

from trace_bite.case_matching import canonical_cases, compare
from trace_bite.normalization import batch_reference, interval, label, resolve_name, time_value
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r
from trace_bite.persistence.models.runtime import ProfessionalSubmission
from trace_bite.trace_registry import RegistryProjection


class ScopeTooLarge(ValueError):
    pass


def bounded(db, query, limit, description):
    rows = db.execute(query.limit(limit + 1)).all()
    if len(rows) > limit:
        raise ScopeTooLarge(f"The selected scope has more than {limit} {description}. Narrow the investigation.")
    return rows


def membership_query(investigation_id, cutoff):
    membership = i.InvestigationCase
    return (select(membership.case_id, membership.classification).where(
        membership.investigation_id == investigation_id, membership.recorded_at <= cutoff,
    ).distinct(membership.case_id).order_by(membership.case_id, membership.revision.desc()))


def evidence_query(investigation, cutoff):
    explicit = select(i.InvestigationEvidence.evidence_version_id).where(
        i.InvestigationEvidence.investigation_id == investigation.id, i.InvestigationEvidence.recorded_at <= cutoff,
    )
    assigned = membership_query(investigation.id, cutoff).subquery()
    lab = select(e.TestResult.evidence_version_id).join(
        e.LaboratorySample, e.LaboratorySample.id == e.TestResult.sample_id,
    ).where(e.LaboratorySample.case_id.in_(select(assigned.c.case_id)))
    return (
        select(e.Evidence, e.EvidenceVersion, e.EvidenceSource, ProfessionalSubmission)
        .join(e.EvidenceVersion, e.EvidenceVersion.evidence_id == e.Evidence.id)
        .join(e.EvidenceSource, e.EvidenceSource.id == e.Evidence.source_id)
        .outerjoin(ProfessionalSubmission, ProfessionalSubmission.source_id == e.EvidenceSource.id)
        .where(e.EvidenceVersion.recorded_at <= cutoff, e.EvidenceSource.recorded_at <= cutoff,
               e.Evidence.is_synthetic == investigation.is_synthetic,
               e.EvidenceSource.is_synthetic == investigation.is_synthetic,
               or_(e.Evidence.case_id.in_(select(assigned.c.case_id)), e.EvidenceVersion.id.in_(explicit),
                   e.EvidenceVersion.id.in_(lab)))
    )


def evidence_ids(rows):
    return {version.id for _, version, _, _ in rows}


def latest_reviews(db, investigation, cutoff):
    return {
        row.finding_key: row for row in db.scalars(select(i.IntegrationReview)
            .where(i.IntegrationReview.investigation_id == investigation.id, i.IntegrationReview.recorded_at <= cutoff)
            .distinct(i.IntegrationReview.finding_key).order_by(i.IntegrationReview.finding_key, i.IntegrationReview.revision.desc()))
    }


def finding_key(investigation_id, code, *anchors):
    return str(uuid5(NAMESPACE_URL, f"trace-bite/{investigation_id}/{code}/" + "/".join(str(x) for x in anchors)))


def normalized_field(field, registry, lab_items):
    name = field.field_path.split("/")[-1]
    raw = field.raw_value
    result = {"path": field.field_path, "raw": raw, "normalized": field.normalized_value, "state": field.value_state,
              "locator": {"kind": field.locator_kind, "reference": field.locator}, "transform": field.transform_version}
    if name == "symptoms" and isinstance(raw, list):
        result["normalized"] = [label(item, "symptom") for item in raw]
    elif name in {"supplier", "supplier_name"} and isinstance(raw, str):
        result["identity"] = resolve_name(raw, [(key, [value]) for key, value in registry.supplier_directory.items()])
    elif name in {"ingredient", "ingredient_name"} and isinstance(raw, str):
        result["identity"] = resolve_name(raw, [(str(key), [value]) for key, value in registry.ingredients.items()], kind="ingredient")
    elif name in {"batch_id", "batch_ref", "batch_label", "batch_reference"} and isinstance(raw, str):
        result["identity"] = batch_reference(raw, lab_items)
    elif name in {"collected_at", "collection_date", "reported_at", "report_date", "onset", "consumed_at"} and raw is not None:
        datetime_value = time_value(raw)
        if datetime_value is not None:
            result["normalized"] = datetime_value
        elif isinstance(raw, str) and len(raw) == 10 and time_value(raw, "UTC"):
            result["normalized"] = {"date": raw, "precision": "day", "timezone": None}
        elif isinstance(raw, dict) and raw.get("precision") in {"unknown", "missing"}:
            result["state"] = raw["precision"]
        elif field.value_state == "known" and label(raw)["state"] == "known":
            result["validation"] = "unresolved_time"
    return result


class EvidenceSnapshot:
    def __init__(self, db, investigation, cutoff, *, lookback_days=30, excluded_versions=()):
        self.db, self.investigation, self.cutoff = db, investigation, cutoff
        self.lookback_days = lookback_days
        self.excluded_versions = set(excluded_versions)
        self.registry = RegistryProjection(db, investigation.is_synthetic, cutoff)
        self.reviews = latest_reviews(db, investigation, cutoff)
        self.findings = {}
        self.history = {}
        self.exposures = []
        self.cases = {}
        self.duplicate_candidates = []
        self.lab_results = []
        self._load()

    def add_finding(self, code, anchors, detail, *, choices=None, versions=()):
        key = finding_key(self.investigation.id, code, *anchors)
        review = self.reviews.get(key)
        self.findings[key] = {
            "id": key, "code": code, "detail": detail, "choices": choices or [],
            "evidence_version_ids": [str(identifier) for identifier in versions],
            "review": {"decision": review.decision, "reason": review.reason, "revision": review.revision,
                       "choice_id": str(review.choice_id) if review.choice_id else None} if review else None,
        }
        return str(review.choice_id) if review and review.decision == "link_candidate" else None

    def _load(self):
        db = self.db
        records = bounded(db, evidence_query(self.investigation, self.cutoff)
                          .where(e.EvidenceVersion.id.not_in(self.excluded_versions)).order_by(e.Evidence.id, e.EvidenceVersion.version),
                          1800, "visible evidence versions")
        statuses = dict(bounded(db, membership_query(self.investigation.id, self.cutoff), 450, "case assignments"))
        sample_rows = db.execute(
            select(e.TestResult, e.LaboratorySample)
            .join(e.LaboratorySample, e.LaboratorySample.id == e.TestResult.sample_id)
            .where(e.TestResult.evidence_version_id.in_(evidence_ids(records)))
        ).all()
        sample_cases = defaultdict(set)
        for result, sample in sample_rows:
            if sample.case_id:
                sample_cases[result.evidence_version_id].add(sample.case_id)
        case_ids = set(statuses)
        current = {}
        for row, version, source, submission in records:
            if row.case_id:
                case_ids.add(row.case_id)
            case_ids.update(sample_cases[version.id])
            self.history[version.id] = {
                "id": str(row.id), "version_id": str(version.id), "version": version.version, "category": row.category,
                "case_ids": sorted(({str(row.case_id)} if row.case_id else set())
                                   | {str(value) for value in sample_cases[version.id]}),
                "source": {"id": str(source.id), "kind": source.kind, "media_type": source.media_type,
                           "document_reference": str(submission.id) if submission and source.private_object_key else None,
                           "submitted_at": source.recorded_at},
                "recorded_at": version.recorded_at, "verification": version.verification, "version_reason": version.reason,
                "extraction": submission.state if submission else "structured_record",
                "collections": [], "fields": [],
            }
            if version.verification != "rejected":
                current[row.id] = version.id
            else:
                current.pop(row.id, None)
        if len(case_ids) > 450:
            raise ScopeTooLarge("The selected scope has more than 450 distinct cases.")
        self.current = set(current.values())
        self.cases = {
            str(case.id): {"id": str(case.id), "person_id": str(case.person_id),
                           "classification": statuses.get(case.id, "undetermined"), "status": case.status,
                           "observations": [], "evidence_version_ids": [], "exposures": []}
            for case in db.scalars(select(e.Case).where(e.Case.id.in_(case_ids), e.Case.is_synthetic == self.investigation.is_synthetic))
        }
        for result, sample in sample_rows:
            view = {
                "id": str(result.id), "sample_id": str(sample.id), "sample_type": sample.kind,
                "label": sample.sample_ref, "collection_date": sample.collected_at, "outcome": result.outcome,
                "organism": result.organism, "test_ref": result.test_ref, "branch_id": str(sample.branch_id) if sample.branch_id else None,
                "batch_id": str(sample.batch_id) if sample.batch_id else None,
                "case_id": str(sample.case_id) if sample.case_id else None, "evidence_version_id": str(result.evidence_version_id),
            }
            self.history[result.evidence_version_id]["collections"].append(view)
            if result.evidence_version_id in self.current:
                self.lab_results.append(view)
        self._fields()
        self._exposures()
        self._relationships()
        self._matching()

    def _fields(self):
        db = self.db
        batches = []
        product_ids = self.registry.products.keys()
        # Batch labels are needed only for scope-limited laboratory reference candidates.
        relevant_batches = {UUID(result["batch_id"]) for result in self.lab_results if result["batch_id"]}
        for batch in db.scalars(select(r.ProductBatch).where(r.ProductBatch.product_id.in_(product_ids),
                                                            r.ProductBatch.id.in_(relevant_batches))):
            product = self.registry.products[batch.product_id][0]
            batches.append({"id": str(batch.id), "label": batch.label, "product_id": str(product.id),
                            "supplier_id": str(product.supplier_id)})
        for value in db.scalars(select(e.FieldProvenance).where(e.FieldProvenance.evidence_version_id.in_(self.history))
                                .order_by(e.FieldProvenance.field_path, e.FieldProvenance.locator)):
            view = normalized_field(value, self.registry, batches)
            self.history[value.evidence_version_id]["fields"].append(view)
            if value.evidence_version_id in self.current and (
                view.get("validation") or (view.get("identity") and view["identity"]["state"] in {"ambiguous", "unscoped_candidate"})
            ):
                self.add_finding("field_requires_review", (value.id,), f"Review the reported {value.field_path} field.",
                                 versions=[value.evidence_version_id])
        for version_id in self.current:
            for case_id in self.history[version_id]["case_ids"]:
                if case_id in self.cases:
                    self.cases[case_id]["evidence_version_ids"].append(str(version_id))
        for observation, name in db.execute(
            select(e.SymptomObservation, e.Symptom.name).join(e.Symptom, e.Symptom.id == e.SymptomObservation.symptom_id)
            .where(e.SymptomObservation.evidence_version_id.in_(self.current))
        ):
            version_id = observation.evidence_version_id
            onset = interval(observation.onset_start, observation.onset_end, observation.precision, observation.reported_timezone)
            view = {"symptom": label(name, "symptom"), "status": observation.presence, "onset": onset,
                    "evidence_version_id": str(version_id)}
            for case_id in self.history[version_id]["case_ids"]:
                if case_id in self.cases:
                    self.cases[case_id]["observations"].append(view)
            if observation.presence == "present" and onset["state"] != "known":
                self.add_finding("onset_" + onset["state"], (observation.id,), "The symptom onset is not dated.",
                                 versions=[version_id])

    def _entity(self, row, kind, value, recorded_id, names):
        identity = {**label(value), "id": recorded_id, "state": "recorded", "candidates": []} if recorded_id else names
        if identity["state"] == "ambiguous":
            options = identity["candidates"]
            choice = self.add_finding(
                "ambiguous_" + kind, (row.id,), f"Multiple plausible {kind} identities; choose only with evidence.",
                choices=[{"id": key, "label": self.registry.branches[key][0].name if kind == "branch"
                          else self._food_name(key)} for key in options], versions=[row.evidence_version_id],
            )
            if choice in options:
                return {**identity, "id": choice, "state": "reviewed_link"}
        return identity

    def _food_name(self, food_id):
        return next((row.name for foods in self.registry.foods.values() for row in foods if str(row.id) == food_id), food_id)

    def _exposures(self):
        rows = self.db.scalars(select(e.FoodExposure).where(e.FoodExposure.evidence_version_id.in_(self.current))
                               .order_by(e.FoodExposure.id)).all()
        self.registry.load({str(row.branch_id) for row in rows if row.branch_id and str(row.branch_id) in self.registry.branches})
        for row in rows:
            evidence = self.history[row.evidence_version_id]
            branch_raw = row.exposure_area
            for field in evidence["fields"]:
                if field["path"].startswith("/exposures/") and isinstance(field["raw"], dict):
                    observed = field["raw"]
                    if observed.get("food_text") == row.reported_food and observed.get("exposure_area") == row.exposure_area:
                        branch_raw = observed.get("establishment_text") or branch_raw
                        break
            recorded_branch = str(row.branch_id) if row.branch_id and str(row.branch_id) in self.registry.branches else None
            branch_candidates = self.registry.branch_match(branch_raw) if row.venue_kind not in {"home", "street_vendor"} else {
                **label(branch_raw), "id": None, "state": "not_applicable", "candidates": [],
            }
            branch = self._entity(row, "branch", branch_raw, recorded_branch, branch_candidates)
            food_candidates = (self.registry.food_match(branch["id"], row.reported_food) if branch["id"] else
                               {**label(row.reported_food), "id": None, "candidates": []})
            food = self._entity(row, "menu item", row.reported_food,
                                str(row.food_item_id) if row.food_item_id and branch["id"] else None, food_candidates)
            timing = interval(row.consumed_start, row.consumed_end, row.precision, row.reported_timezone)
            recipes = self.registry.reconstruct(branch["id"], food["id"], timing, self.lookback_days)
            exposed_cases = [identifier for identifier in evidence["case_ids"] if identifier in self.cases]
            view = {
                "id": str(row.id), "case_ids": exposed_cases, "evidence_version_id": str(row.evidence_version_id),
                "venue_kind": row.venue_kind, "area": label(row.exposure_area), "timing": timing,
                "branch": branch, "branch_details": self.registry.branch_info(branch["id"]) if branch["id"] else None,
                "food": food, "recipes": recipes,
            }
            self.exposures.append(view)
            for identifier in exposed_cases:
                self.cases[identifier]["exposures"].append(view)
            if timing["state"] != "known":
                self.add_finding("consumption_" + timing["state"], (row.id,), "Consumption timing cannot be resolved.",
                                 versions=[row.evidence_version_id])
            if not branch["id"] and row.venue_kind not in {"home", "street_vendor", "other"}:
                self.add_finding("unlinked_establishment", (row.id,), "No confirmed registry branch is available.",
                                 versions=[row.evidence_version_id])
            if branch["id"] and not recipes:
                self.add_finding("missing_dated_recipe", (row.id,), "No recipe revision can be attributed to this meal window.",
                                 versions=[row.evidence_version_id])
            for recipe in recipes:
                for ingredient in recipe["ingredients"]:
                    if not ingredient["deliveries"]:
                        self.add_finding("missing_delivery", (row.id, ingredient["id"]), "No dated delivery was found for this ingredient.",
                                         versions=[row.evidence_version_id])
                    for delivery in ingredient["deliveries"]:
                        if not delivery["batch_id"]:
                            self.add_finding("missing_batch", (delivery["id"],), "The delivery did not provide a usable batch reference.",
                                             versions=[row.evidence_version_id])
                    for conflict in ingredient["delivery_conflicts"]:
                        self.add_finding("supplier_conflict", (conflict["delivery_id"], *conflict["revision_ids"]),
                                         "Overlapping versions name different suppliers for this delivery.",
                                         versions=[row.evidence_version_id])

    def _relationships(self):
        self.relationships = []
        db = self.db
        scope = set(self.history)
        for item in db.scalars(select(i.EvidenceRelationship).where(
            i.EvidenceRelationship.investigation_id == self.investigation.id, i.EvidenceRelationship.recorded_at <= self.cutoff,
            i.EvidenceRelationship.from_version_id.in_(scope), i.EvidenceRelationship.to_version_id.in_(scope),
        )):
            self.relationships.append({"id": str(item.id), "from": str(item.from_version_id), "to": str(item.to_version_id),
                                       "relationship": item.relationship, "reason": item.reason})
        for issue in db.scalars(select(e.EvidenceIssue).where(e.EvidenceIssue.evidence_version_id.in_(self.current),
                                                             e.EvidenceIssue.recorded_at <= self.cutoff)):
            other = issue.other_version_id
            if other and other not in scope:
                continue
            refs = [issue.evidence_version_id, *([other] if other else [])]
            self.add_finding(issue.code, (issue.id,), issue.detail, versions=refs)
            if other:
                self.relationships.append({"id": str(issue.id), "from": str(refs[0]), "to": str(refs[1]),
                                           "relationship": "contradicts", "reason": issue.detail})
        results = defaultdict(list)
        for lab in self.lab_results:
            results[(lab["sample_id"], lab["test_ref"], label(lab["organism"])["normalized"])].append(lab)
        for comparisons in results.values():
            for left, right in combinations(comparisons, 2):
                if {left["outcome"], right["outcome"]} == {"positive", "negative"}:
                    self.add_finding("conflicting_lab_findings", tuple(sorted((left["id"], right["id"]))),
                                     "Results disagree for the same sample and reported target.",
                                     versions=[left["evidence_version_id"], right["evidence_version_id"]])
        for case in self.cases.values():
            for left, right in combinations(case["exposures"], 2):
                matching_place = left["branch"]["id"] and left["branch"]["id"] == right["branch"]["id"]
                if (left["evidence_version_id"] != right["evidence_version_id"] and matching_place
                    and left["food"]["normalized"] and left["food"]["normalized"] == right["food"]["normalized"]
                    and left["timing"]["end"] and right["timing"]["end"]
                    and (left["timing"]["end"] < right["timing"]["start"] or right["timing"]["end"] < left["timing"]["start"])):
                    self.add_finding("inconsistent_consumption_time", tuple(sorted((left["id"], right["id"]))),
                                     "Reports for the same case and meal description give disjoint time intervals; they may describe separate meals.",
                                     versions=[left["evidence_version_id"], right["evidence_version_id"]])

    def _matching(self):
        ids = [UUID(key) for key in self.cases]
        known = {}
        for match, decision in self.db.execute(
            select(e.DuplicateCaseMatch, e.DuplicateDecision)
            .outerjoin(e.DuplicateDecision, and_(e.DuplicateDecision.match_id == e.DuplicateCaseMatch.id,
                                                  e.DuplicateDecision.recorded_at <= self.cutoff))
            .where(e.DuplicateCaseMatch.case_a_id.in_(ids), e.DuplicateCaseMatch.case_b_id.in_(ids),
                   e.DuplicateCaseMatch.recorded_at <= self.cutoff)
            .distinct(e.DuplicateCaseMatch.id).order_by(e.DuplicateCaseMatch.id, e.DuplicateDecision.revision.desc())
        ):
            known[str(match.case_a_id), str(match.case_b_id)] = (match, decision)
        features = []
        for case in sorted(self.cases.values(), key=lambda item: item["id"]):
            present = [item for item in case["observations"] if item["status"] == "present"]
            features.append({
                "id": case["id"], "person_id": case["person_id"], "symptoms": {item["symptom"]["normalized"] for item in present},
                "onsets": [item["onset"]["start"] for item in present],
                "exposures": [{"branch": item["branch"]["id"], "food": item["food"]["normalized"],
                               "start": item["timing"]["start"]} for item in case["exposures"]],
            })
        merged = []
        for left, right in combinations(features, 2):
            keys = left["id"], right["id"]
            match, decision = known.get(keys, (None, None))
            category, reasons = compare(left, right)
            if match:
                reasons.append(match.rationale)
                category = "possible_match"
            if decision and decision.decision == "merge":
                category = "confirmed_match"
                merged.append((*keys, decision.keep_side))
            elif decision and decision.decision == "separate":
                category = "distinct_record"
            if category == "possible_match" or decision:
                self.duplicate_candidates.append({
                    "id": finding_key(self.investigation.id, "duplicate", *keys), "case_ids": list(keys), "category": category,
                    "rationale": reasons, "revision": decision.revision if decision else 0,
                    "decision": decision.decision if decision else None,
                })
        self.groups = canonical_cases(self.cases, merged)

    def view(self):
        return {
            "investigation_id": str(self.investigation.id), "cutoff": self.cutoff,
            "case_count": len(self.groups), "original_case_count": len(self.cases),
            "canonical_groups": self.groups,
            "cases": [{key: value for key, value in case.items() if key not in {"person_id", "exposures"}}
                      for case in self.cases.values()],
            "evidence": [self.history[version] for version in sorted(self.current)],
            "exposures": self.exposures, "duplicate_candidates": self.duplicate_candidates,
            "findings": list(self.findings.values()), "relationships": self.relationships,
        }
