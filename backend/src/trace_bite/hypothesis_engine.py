"""Evidence-derived candidates and explainable, uncalibrated ordinal ranking."""

from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from importlib.resources import files
import json
from uuid import NAMESPACE_URL, uuid5

from trace_bite.normalization import label, spelling

CONFIG = json.loads(files("trace_bite").joinpath("reasoning_config.json").read_text(encoding="utf-8"))
LIMITATIONS = {
    "exposure": "Overlapping reports and common supply records do not establish individual exposure to a lot.",
    "laboratory": "The sampled material, verification and linkage determine relevance. A negative result does not rule out an exposure.",
    "clinical": "Symptoms and incubation intervals describe compatibility at group level.",
    "study": "Association estimates require a documented comparison design and do not establish causation.",
}


@dataclass
class Signal:
    code: str
    group: str
    points: int
    reason: str
    evidence_ids: list[str] = field(default_factory=list)
    reference_ids: list[str] = field(default_factory=list)
    conflict_ids: list[str] = field(default_factory=list)


@dataclass
class Candidate:
    kind: str
    entity: str
    label: str
    target: dict = field(default_factory=dict)
    matches: dict = field(default_factory=dict)
    paths: dict = field(default_factory=dict)
    signals: list[Signal] = field(default_factory=list)
    missing: set[str] = field(default_factory=set)

    @property
    def key(self):
        return self.kind + ":" + self.entity

    @property
    def dimension(self):
        return "clinical_profile" if self.kind == "pathogen" else "source"

    def add(self, code, group, message, evidence=(), citations=(), *, points=None, conflicts=()):
        self.signals.append(Signal(
            code, group, CONFIG["weights"].get(code, 0) if points is None else points,
            message, sorted(set(evidence)), sorted(set(citations)), sorted(set(conflicts)),
        ))

    def documented_path(self, meal, recipe, ingredient, delivery):
        key = (meal["id"], delivery["id"])
        self.paths[key] = {
            "exposure_id": meal["id"], "evidence_version_id": meal["evidence_version_id"],
            "branch_id": meal["branch"]["id"], "recipe_version_id": recipe["id"],
            "ingredient_id": ingredient["id"], "supplier_id": delivery["supplier_id"],
            "delivery_revision_id": delivery["id"], "batch_id": delivery["batch_id"], "use": "candidate",
        }


def normalized_terms(items):
    return {value for item in items if (value := label(item, "ingredient")["normalized"])}


def organism_match(value, profile):
    observed = spelling(value)
    if not observed:
        return False
    aliases = [spelling(name) for name in profile["aliases"] if len(spelling(name)) >= 4]
    return any(observed == name or observed.startswith(name + " ") for name in aliases)


def collect_candidates(patients, labs, corpus, timing, clusters):
    candidates = {}

    def get(kind, key, name, **target):
        identifier = kind + ":" + key
        return candidates.setdefault(identifier, Candidate(kind, key, name, target))

    unknown = get("unknown", "unresolved", "Source remains unknown")
    unrelated = get("unrelated", "alternative", "Unrelated or non-foodborne illnesses")
    multiple = get("multiple", "alternatives", "More than one source or exposure pathway")
    unknown.missing.add("Independent evidence that can distinguish the competing source explanations.")
    for case in sorted(patients.values(), key=lambda row: row["id"]):
        if not case["affected"]:
            continue
        for meal in sorted(case["exposures"], key=lambda row: row["id"]):
            version = meal["evidence_version_id"]
            branch = meal["branch_details"]
            food = meal["food"]
            if food["id"]:
                get("food", food["id"], food["raw"] or "Attributed menu item", food_id=food["id"]).matches[case["id"]] = version
            if branch:
                for kind, prefix in (("restaurant", "Meal setting"), ("preparation", "Preparation records"),
                                     ("storage", "Storage records"), ("cross_contamination", "Cross-contamination alternative")):
                    get(kind, branch["id"], prefix + " at " + branch["name"], branch_id=branch["id"]).matches[case["id"]] = version
            if "water" in (food["normalized"] or "").split():
                area = meal["area"]["normalized"]
                key = branch["id"] if branch else area or "unlocated"
                get("water", key, "Reported water exposure" + (" · "+branch["name"] if branch else ""),
                    branch_id=branch["id"] if branch else None, area=area).matches[case["id"]] = version
            for recipe in meal["recipes"]:
                for ingredient in recipe["ingredients"]:
                    linked = get("ingredient", ingredient["id"], ingredient["name"]["raw"], ingredient_id=ingredient["id"])
                    linked.matches[case["id"]] = version
                    for supplier in ingredient["supplier_links"]:
                        get("supplier", supplier["supplier_id"], supplier["supplier"],
                            supplier_id=supplier["supplier_id"]).matches[case["id"]] = version
                    for delivery in ingredient["deliveries"]:
                        supplier = get("supplier", delivery["supplier_id"], delivery["supplier"], supplier_id=delivery["supplier_id"])
                        supplier.matches[case["id"]] = version
                        supplier.documented_path(meal, recipe, ingredient, delivery)
                        linked.documented_path(meal, recipe, ingredient, delivery)
                        if delivery["batch_id"]:
                            batch = get("shared_batch", delivery["batch_id"], delivery["batch"], batch_id=delivery["batch_id"],
                                        supplier_id=delivery["supplier_id"], ingredient_id=ingredient["id"])
                            batch.matches[case["id"]] = version
                            batch.documented_path(meal, recipe, ingredient, delivery)
    for lab in sorted(labs, key=lambda row: row["id"]):
        if lab["sample_type"] == "water":
            key = lab["branch_id"] or "unlocated"
            get("water", key, "Water pathway from an attributed sample", branch_id=lab["branch_id"])
        if lab["batch_id"] and "shared_batch:" + lab["batch_id"] not in candidates:
            get("shared_batch", lab["batch_id"], "Batch referenced by laboratory evidence", batch_id=lab["batch_id"])

    time_profiles = defaultdict(lambda: defaultdict(list))
    for event in timing["exposures"]:
        for match in event.get("references", []):
            time_profiles[match["profile_id"]][event["case_id"]].append((event["evidence_version_id"], match))
    for profile_id, profile in corpus.profiles.items():
        symptom_set = normalized_terms(term for group in profile["symptoms"] for term in group["terms"])
        matches = [case for case in patients.values() if case["affected"] and case["symptoms"] & symptom_set]
        attributed = any(organism_match(lab["organism"], profile) for lab in labs)
        if not matches and not attributed:
            continue
        candidate = get("pathogen", profile_id, profile["name"], profile_id=profile_id)
        assess_profile(candidate, profile, matches, time_profiles[profile_id])
    if len(clusters["clusters"]) > 1:
        that_group = {entry["reference"] for cluster in clusters["clusters"] for entry in cluster["patterns"]
                      if entry["kind"] in {"branch", "batch"}}
        if len(that_group) > 1:
            multiple.add("multiple_patterns", "exposure", "Multiple candidate groups have distinct exposure patterns.",
                         [key for cluster in clusters["clusters"] for key in cluster["evidence_version_ids"]])
    multiple.missing.add("Independent evidence linking or separating the candidate clusters.")
    if len(clusters["unclustered_case_ids"]) >= 2:
        unrelated.add("dispersed_cases", "exposure", "Some eligible cases remain outside the candidate groups.",
                      [key for identifier in clusters["unclustered_case_ids"] for key in patients[identifier]["evidence"]])
    unrelated.missing.add("Documented alternative exposures and a comparable background population.")
    return candidates.values()


def assess_profile(candidate, profile, patients, by_case):
    compatible, outside, overlap_refs, outside_refs = set(), set(), set(), set()
    signals = set()
    source_ids = {item["source"] for item in profile["symptoms"]}
    observed_foods = set()
    for case in patients:
        scoped = by_case.get(case["id"], [])
        wavelengths = [(key, window) for key, match in scoped for window in match["interval_comparison"]]
        candidate.matches[case["id"]] = case["evidence"][0] if case["evidence"] else ""
        observed_foods |= normalized_terms(meal["food"]["raw"] for meal in case["exposures"])
        observed_foods |= normalized_terms(part["name"]["raw"] for meal in case["exposures"]
                                          for recipe in meal["recipes"] for part in recipe["ingredients"])
        for key, entry in wavelengths:
            if entry["compatibility"] in {"overlap", "within_open_bound"}:
                compatible.add(case["id"])
                overlap_refs.add(entry["source"])
                signals.add(key)
        checked = [(key, entry) for key, entry in wavelengths if entry["compatibility"] != "qualitative_reference_only"]
        if checked and all(entry["compatibility"].startswith("outside_") for _, entry in checked):
            outside.update(key for key, _ in checked)
            outside_refs.update(entry["source"] for _, entry in checked)
    if compatible:
        candidate.add("compatible_syndrome", "clinical", f"{len(compatible)} case groups have compatible symptoms and cited timing.",
                      signals, overlap_refs | source_ids)
    elif patients:
        candidate.add("symptom_context", "clinical", "Reported symptoms overlap the profile; usable corroborating timing is limited.",
                      [key for case in patients for key in case["evidence"]], source_ids, points=1)
    if outside:
        candidate.add("incompatible_interval", "clinical", "For some observations, the dated exposure interval is outside all comparable referenced windows.",
                      outside, outside_refs)
    food_sources = {group["source"] for group in profile["food_associations"] if normalized_terms(group["terms"]) & observed_foods}
    if food_sources:
        candidate.add("compatible_food", "clinical", "An attributed food or recipe ingredient matches a non-exclusive catalog category.",
                      [meal["evidence_version_id"] for person in patients for meal in person["exposures"]], food_sources)
    candidate.missing.add("Independent, reviewed confirmation of the clinical pattern.")


def lab_applies(lab, candidate, corpus):
    if candidate.kind == "pathogen":
        return organism_match(lab["organism"], corpus.profiles[candidate.entity])
    if candidate.kind == "water":
        return lab["sample_type"] == "water" and (
            lab["branch_id"] == candidate.target.get("branch_id") if lab["branch_id"] else candidate.entity == "unlocated")
    if candidate.kind == "shared_batch":
        return lab["batch_id"] == candidate.entity
    # A sample at a restaurant cannot distinguish storage from preparation or demonstrate batch use.
    return candidate.kind == "restaurant" and lab["branch_id"] == candidate.target["branch_id"] and lab["sample_type"] != "water"


def review_labs(candidate, labs, evidence, corpus):
    specimens = defaultdict(list)
    for lab in labs:
        if lab_applies(lab, candidate, corpus):
            specimens[lab["sample_id"]].append(lab)
    if not specimens:
        candidate.missing.add("Relevant, attributed laboratory evidence.")
    for matches in specimens.values():
        outcomes = {lab["outcome"] for lab in matches}
        ids = [lab["evidence_version_id"] for lab in matches]
        flags = outcomes & {"positive", "negative"}
        if len(flags) == 2:
            candidate.add("conflicting_sample", "laboratory", "The same sample has positive and negative attributed results. This block is neutral.",
                          ids, conflicts=ids)
            candidate.missing.add("Clarification of the contradictory laboratory records.")
        elif "positive" in flags:
            positive = [lab for lab in matches if lab["outcome"] == "positive"]
            verified = [lab for lab in positive if evidence.get(lab["evidence_version_id"]) == "verified"]
            # Case-attributed laboratory observations share a clinical episode with symptom and onset reports.
            group = "clinical_laboratory" if candidate.dimension == "clinical_profile" else "laboratory"
            unlocated_water = candidate.kind == "water" and not candidate.target.get("branch_id")
            if unlocated_water:
                candidate.missing.add("A verified location linking the water sample to the reported exposures.")
            candidate.add(
                "reviewed_laboratory_positive" if verified and not unlocated_water else "unverified_laboratory_positive",
                group, "A positive reviewed result matches the proposed sample scope." if verified and not unlocated_water
                else "An attributed positive result has limited verification or exposure linkage.",
                [lab["evidence_version_id"] for lab in verified or positive],
            )
        elif "negative" in flags:
            candidate.add("linked_laboratory_negative", "laboratory", "A linked negative finding is limited to the sampled material.",
                          [lab["evidence_version_id"] for lab in matches if lab["outcome"] == "negative"])
        else:
            candidate.add("incomplete_sample", "laboratory", "The result is pending, missing, or inconclusive.", ids)
            candidate.missing.add("A conclusive result for the relevant material.")


def assess_exposure(candidate, evidence, findings, inspections, study):
    ids = {key for key in candidate.matches.values() if key}
    if candidate.kind in {"shared_batch", "supplier", "ingredient", "food", "restaurant", "water"} and ids:
        if candidate.kind == "shared_batch":
            precise = len(candidate.matches) >= 2 and len({path["branch_id"] for path in candidate.paths.values()}) >= 2
            code = "specific_batch" if precise else "linked_supplier"
            why = "Dated records link the same lot to candidate meals at multiple branches." if precise else "A dated lot link exists for a limited set of observed meals."
        elif candidate.kind == "supplier":
            code, why = "linked_supplier", "A supplier or delivery link appears in the observed meal records."
        elif len(candidate.matches) >= 2:
            code, why = "shared_exposure", f"{len(candidate.matches)} canonical case groups have a related exposure or recipe link."
        else:
            code, why = "single_exposure", "One case group has an attributed exposure or recipe link."
        candidate.add(code, "exposure", why, ids)
    if candidate.kind in {"preparation", "storage", "cross_contamination", "restaurant"}:
        if candidate.target.get("branch_id") in inspections:
            candidate.add("inspection_context", "inspection", "An independently recorded assessment exists for this branch. Review its scope and date.",
                          points=0)
        candidate.missing.add("A contemporaneous reviewed record distinguishing local preparation, storage or another pathway.")
    for item in findings:
        references = ids & set(item["evidence_version_ids"])
        if references and item["code"] in {"supplier_conflict", "inconsistent_consumption_time"}:
            candidate.add("conflicting_trace", "uncertainty", item["detail"], references)
    if study and candidate.kind not in {"pathogen", "unknown", "multiple", "unrelated"} and (
        spelling(candidate.label) == spelling(study.get("exposure_definition"))
    ):
        lower = (study["odds_ratio"]["confidence_95"] or [None, None])[0]
        if lower is not None and lower > 1:
            candidate.add("sensitive_comparison", "study", "The reviewed comparison for this named exposure has an odds-ratio interval above one.",
                          [str(study["evidence_version_id"])])
    if candidate.kind in {"food", "ingredient", "supplier", "shared_batch"}:
        candidate.missing.add("Independent evidence confirming that the specific food or lot was used in the reported meal.")
    if ids and not any(evidence.get(key) == "verified" for key in ids):
        candidate.missing.add("Independent verification of the reported exposure links.")


def group_points(candidate, modifier=None):
    groups = defaultdict(list)
    for signal in candidate.signals:
        group = signal.group
        if candidate.dimension == "clinical_profile" and group in {"clinical", "clinical_laboratory", "laboratory"}:
            group = "clinical_laboratory"
        groups[group].append(modifier(signal) if modifier else signal.points)
    # Retain one strongest signal in each direction per dependency block.
    return {group: min(CONFIG["ceilings"][group], max(0, *points)) + max(-CONFIG["ceilings"][group], min(0, *points))
            for group, points in sorted(groups.items())}


def source_gate(candidate):
    return (sum(group_points(candidate).values()) >= CONFIG["source_gate_minimum_score"]
            and sum(value > 0 for value in group_points(candidate).values()) >= CONFIG["source_gate_minimum_groups"]
            and any(signal.code == "reviewed_laboratory_positive" or signal.group == "study" and signal.points > 0
                    for signal in candidate.signals))


def strongest(candidates, scores):
    best = max((scores[item.key] for item in candidates), default=None)
    return sorted(item.key for item in candidates if scores[item.key] == best)


def score_ranks(scores):
    shared_ranks = {}
    for position, points in enumerate(sorted(scores.values(), reverse=True), start=1):
        shared_ranks.setdefault(points, position)
    return {key: shared_ranks[points] for key, points in scores.items()}


def sensitivity(candidates):
    sources = [row for row in candidates if row.dimension == "source"]
    scores = {row.key: sum(group_points(row).values()) for row in sources}
    base = strongest(sources, scores)
    scenarios = {
        "weaken_reviewed_laboratory_reliability": lambda row: sum(group_points(
            row, lambda signal: min(signal.points, 1) if signal.code == "reviewed_laboratory_positive" else signal.points,
        ).values()),
        "supplier_link_disproved": lambda row: sum(group_points(
            row, lambda signal: 0 if signal.code in {"linked_supplier", "specific_batch"} else signal.points,
        ).values()),
        "unknown_source_prior_favored": lambda row: scores[row.key] + (
            CONFIG["sensitivity_prior_points"] if row.kind in {"unknown", "unrelated"} else 0
        ),
    }
    for label_name, rule in (("missing_evidence_becomes_supportive", 2), ("new_laboratory_contradiction", -2),
                             ("new_linked_laboratory_support", 3)):
        challengers = [row for row in sources if row.key not in base and row.kind != "unknown"]
        target = strongest(challengers, scores)[:1] if rule > 0 else base
        scenarios[label_name] = lambda row, n=rule, keys=target: scores[row.key] + (n if row.key in keys else 0)
    results = []
    before = score_ranks(scores)
    for name, method in scenarios.items():
        changed_scores = {row.key: method(row) for row in sources}
        after = score_ranks(changed_scores)
        leaders = strongest(sources, changed_scores)
        results.append({
            "scenario": name, "leading_candidate_keys": leaders, "changed": leaders != base,
            "score_changes": {key: changed_scores[key] - points for key, points in scores.items() if changed_scores[key] != points},
            "rank_changes": {key: {"before": position, "after": after[key]} for key, position in before.items() if after[key] != position},
            "illustrative": True,
        })
    return results


def rank(investigation_id, patients, labs, evidence, findings, inspections, corpus, timing, clusters, study=None):
    proposed = list(collect_candidates(patients, labs, corpus, timing, clusters))
    kinds = Counter()
    retained = []
    for row in sorted(proposed, key=lambda value: (value.kind, -len(value.matches), -len(value.paths), value.key)):
        if kinds[row.kind] >= CONFIG["max_candidates_per_kind"]:
            continue
        kinds[row.kind] += 1
        assess_exposure(row, evidence, findings, inspections, study)
        review_labs(row, labs, evidence, corpus)
        retained.append(row)
    diagnostics = sensitivity(retained)
    rows = []
    for dimension in ("source", "clinical_profile"):
        cohort = [candidate for candidate in retained if candidate.dimension == dimension]
        def score(candidate):
            return sum(group_points(candidate).values())
        cohort.sort(key=lambda row: (-score(row), row.key))
        last, position = None, 0
        for index, item in enumerate(cohort, 1):
            points = score(item)
            if points != last:
                position, last = index, points
            supporting = {key for signal in item.signals if signal.points > 0 for key in signal.evidence_ids}
            contrary = {key for signal in item.signals if signal.points < 0 for key in signal.evidence_ids}
            contrary |= {key for signal in item.signals for key in signal.conflict_ids}
            groups = group_points(item)
            rows.append({
                "id": str(uuid5(NAMESPACE_URL, f"trace-bite/{investigation_id}/hypothesis/{item.key}")),
                "key": item.key, "kind": item.kind, "dimension": dimension, "description": item.label,
                "target": item.target, "rank": position, "relative_evidence_points": points,
                "support_level": ("unresolved_alternative" if item.kind in {"unknown", "unrelated", "multiple"} else
                                  "corroborated_candidate" if item.dimension == "source" and source_gate(item) else
                                  "compatible_or_limited" if points > 0 else "insufficient_support"),
                "posterior": None, "supporting_evidence_ids": sorted(supporting),
                "contradictory_evidence_ids": sorted(contrary), "missing_evidence": sorted(item.missing),
                "scientific_reference_ids": sorted({key for signal in item.signals for key in signal.reference_ids}),
                "inspection_record_ids": inspections.get(item.target.get("branch_id"), []),
                "supply_chain_paths": [item.paths[key] for key in sorted(item.paths)],
                "evidence_groups": groups, "signals": [asdict(signal) for signal in item.signals],
                "independent_supporting_groups": sum(value > 0 for value in groups.values()),
                "explanation": f"Relative support: {points} ordinal points across {len(groups)} evidence blocks.",
                "limitations": list(LIMITATIONS.values()),
            })
    highest = next((row for row in rows if row["dimension"] == "source"), None)
    corroborated = [row["key"] for row in rows if row["support_level"] == "corroborated_candidate"]
    return {
        "mode": "qualitative_ordinal", "model_version": CONFIG["version"], "probabilities_available": False,
        "score_scale": CONFIG["scale"], "assumptions": CONFIG["assumptions"],
        "outcome": "ranked" if highest and highest["key"] in corroborated else
                   "cluster_not_supported" if not clusters["clusters"] and clusters["unclustered_case_ids"] else "insufficient_evidence",
        "leading_source_key": highest["key"] if highest else None, "unknown_source_retained": True,
        "candidate_limits": {"omitted": len(proposed) - len(retained), "per_kind": CONFIG["max_candidates_per_kind"]},
        "hypotheses": rows, "sensitivity": diagnostics, "ranking_unstable": any(item["changed"] for item in diagnostics),
    }
