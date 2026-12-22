"""Candidate detection and descriptive or design-gated epidemiology."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
from itertools import combinations
from math import asin, cos, isfinite, radians, sin, sqrt

from scipy.stats import fisher_exact
from scipy.stats.contingency import odds_ratio, relative_risk

from trace_bite.knowledge import get_retriever
from trace_bite.normalization import label


@dataclass(frozen=True)
class ClusterConfig:
    window_hours: int = 72
    radius_km: float = 5
    symptom_similarity: float = 0.35
    min_members: int = 3


def patient_profiles(snapshot):
    profiles = {}
    for representative, original in snapshot.groups.items():
        cases = [snapshot.cases[key] for key in original]
        trusted = [case for case in cases if case["classification"] != "excluded"]
        if not trusted:
            continue
        present = [event for case in trusted for event in case["observations"] if event["status"] == "present"]
        symptoms = {event["symptom"]["normalized"] for event in present if event["symptom"]["normalized"]}
        by_symptom = defaultdict(list)
        for event in present:
            if event["onset"]["state"] == "known":
                by_symptom[event["symptom"]["normalized"]].append(event["onset"])
        intervals = [(max(event["start"] for event in observations), min(event["end"] for event in observations))
                     for observations in by_symptom.values()]
        timing_conflict = any(end < start for start, end in intervals)
        lower = min((start for start, _ in intervals), default=None)
        upper = min((end for _, end in intervals), default=None)
        profiles[representative] = {
            "id": representative, "case_ids": original, "symptoms": symptoms,
            "affected": any(case["classification"] == "affected" or case["status"] == "symptomatic" for case in trusted),
            "start": lower if not timing_conflict else None, "end": upper if not timing_conflict else None,
            "timing_conflict": timing_conflict,
            "exposures": [item for case in trusted for item in case["exposures"]],
            "evidence": sorted({item for case in trusted for item in case["evidence_version_ids"]}),
        }
    return profiles


def km(first, second):
    a, b = radians(first["latitude"]), radians(second["latitude"])
    latitude = b - a
    longitude = radians(second["longitude"] - first["longitude"])
    value = sin(latitude / 2) ** 2 + cos(a) * cos(b) * sin(longitude / 2) ** 2
    return 6371.0088 * 2 * asin(min(1, sqrt(value)))


def meal_signals(meal):
    branch = meal["branch"]["id"]
    food = meal["food"]["id"]
    signals = {("branch", branch)} if branch else set()
    if food:
        signals.add(("food", food))
    for recipe in meal["recipes"]:
        for ingredient in recipe["ingredients"]:
            signals.add(("ingredient", ingredient["id"]))
            for delivery in ingredient["deliveries"]:
                signals.add(("supplier", delivery["supplier_id"]))
                if delivery["batch_id"]:
                    signals.add(("batch", delivery["batch_id"]))
    return signals


def compatible_pair(first, second, config):
    if not first["start"] or not second["start"]:
        return None
    distance = max(first["start"], second["start"]) - min(first["end"], second["end"])
    if distance > timedelta(hours=config.window_hours):
        return None
    symptom_union = first["symptoms"] | second["symptoms"]
    if not symptom_union or len(first["symptoms"] & second["symptoms"]) / len(symptom_union) < config.symptom_similarity:
        return None
    links = set()
    for left in first["exposures"]:
        for right in second["exposures"]:
            shared = meal_signals(left) & meal_signals(right)
            if left["timing"]["start"] and right["timing"]["start"]:
                separation = max(left["timing"]["start"], right["timing"]["start"]) - min(left["timing"]["end"], right["timing"]["end"])
                if separation > timedelta(hours=config.window_hours):
                    continue
            near = False
            left_branch = left["branch_details"]
            right_branch = right["branch_details"]
            if left_branch and right_branch:
                a, b = left_branch["coordinates"]["normalized"], right_branch["coordinates"]["normalized"]
                near = a is not None and b is not None and km(a, b) <= config.radius_km
            area = left["area"]["normalized"]
            shared_area = area and area == right["area"]["normalized"]
            specific = any(kind in {"branch", "batch", "food"} for kind, _ in shared)
            if near or shared_area or specific:
                links.update(shared)
                if near:
                    links.add(("location", "within_radius"))
                if shared_area:
                    links.add(("location", "same_reported_area"))
    return sorted(links) or None


def detect(profiles, config):
    eligible = [row for row in profiles.values() if row["affected"] and row["start"] and row["symptoms"]]
    eligible.sort(key=lambda row: (row["start"], row["id"]))
    by_id = {person["id"]: person for person in eligible}
    links = {}
    for first, second in combinations(eligible, 2):
        flags = compatible_pair(first, second, config)
        if flags:
            links[frozenset((first["id"], second["id"]))] = flags
    groups = []
    # Complete-link grouping prevents adjacent short gaps from creating a long chain.
    for patient in eligible:
        identifier = patient["id"]
        group = next((group for group in groups if all(frozenset((identifier, other)) in links for other in group)), None)
        if group is None:
            groups.append([identifier])
        else:
            group.append(identifier)
    clusters = []
    for group in groups:
        if len(group) < config.min_members:
            continue
        signals = Counter((kind, ref) for first, second in combinations(group, 2)
                          for kind, ref in links[frozenset((first, second))])
        common = set.intersection(*(set(link) for link in (
            links[frozenset((first, second))] for first, second in combinations(group, 2)
        )))
        specific = any(kind in {"batch", "food", "branch"} for kind, _ in common)
        clusters.append({
            "id": f"candidate-{len(clusters) + 1}", "status": "candidate_for_review", "case_ids": group,
            "signal_level": "shared_exposure" if specific else "geotemporal_only",
            "earliest_onset": min(by_id[key]["start"] for key in group),
            "latest_onset": max(by_id[key]["end"] for key in group),
            "patterns": [{"kind": kind, "reference": ref, "linked_pairs": count}
                         for (kind, ref), count in sorted(signals.items())],
            "evidence_version_ids": sorted({key for item in group for key in by_id[item]["evidence"]}),
        })
    clustered = {identifier for cluster in clusters for identifier in cluster["case_ids"]}
    return {
        "clusters": clusters, "unclustered_case_ids": [person["id"] for person in eligible if person["id"] not in clustered],
        "missing_timing_or_symptoms": sum(row["affected"] and not (row["start"] and row["symptoms"]) for row in profiles.values()),
        "missing_geography": sum(row["affected"] and not any(meal["branch_details"] or meal["area"]["normalized"]
                                                              for meal in row["exposures"]) for row in profiles.values()),
    }


def exposure_intervals(profiles):
    catalog = get_retriever(keyword_only=True).corpus
    result = []
    for patient in profiles.values():
        if not patient["affected"]:
            continue
        for meal in patient["exposures"]:
            item = {"case_id": patient["id"], "exposure_id": meal["id"], "evidence_version_id": meal["evidence_version_id"]}
            if not patient["start"] or meal["timing"]["state"] != "known":
                result.append({**item, "state": "unknown", "reason": "An exposure or onset interval is missing or unresolved."})
                continue
            lower = (patient["start"] - meal["timing"]["end"]).total_seconds() / 3600
            upper = (patient["end"] - meal["timing"]["start"]).total_seconds() / 3600
            if upper < 0:
                result.append({**item, "state": "onset_precedes_exposure", "lower_hours": lower, "upper_hours": upper})
                continue
            considered = []
            for profile in catalog.profiles.values():
                symptoms = {label(term, "symptom")["normalized"] for entry in profile["symptoms"] for term in entry["terms"]}
                if not (symptoms & patient["symptoms"]):
                    continue
                view = catalog.profile_view(profile["id"], onset=(max(0, lower), upper))
                considered.append({"profile_id": profile["id"], "name": profile["name"],
                                   "interval_comparison": view["interval_comparison"],
                                   "source_ids": sorted({row["source"] for row in profile["incubation"]})})
            result.append({**item, "state": "uncertain_order" if lower < 0 else "dated",
                           "lower_hours": lower, "upper_hours": upper, "references": considered})
    return {"catalog_version": catalog.version, "exposures": result,
            "interpretation": "Timing and symptoms provide compatibility information for review."}


def descriptive(profiles):
    cases = [row for row in profiles.values() if row["affected"]]
    curve, symptoms, foods = Counter(), Counter(), Counter()
    undated = 0
    for row in cases:
        symptoms.update(row["symptoms"])
        foods.update({meal["food"]["normalized"] for meal in row["exposures"] if meal["food"]["normalized"]})
        if row["start"] and row["start"].date() == row["end"].date():
            curve[row["start"].date().isoformat()] += 1
        else:
            undated += 1
    return {"case_count": len(cases), "observed_people": len(profiles), "symptom_frequencies": dict(symptoms.most_common()),
            "food_exposure_frequencies": dict(foods.most_common()), "onset_curve_utc": dict(sorted(curve.items())),
            "uncertain_onset_day_count": undated, "limitation": "Frequencies describe observed records and reviewed duplicates only."}


def historical_comparison(profiles, window_end, window_days, prior_windows, coverage_start):
    if not coverage_start or coverage_start > window_end - timedelta(days=window_days * (prior_windows + 1)):
        return {"state": "unavailable", "reason": "Comparable reporting coverage has not been documented."}
    windows = [0] * (prior_windows + 1)
    for person in profiles.values():
        if not person["affected"] or not person["start"] or person["end"] >= window_end:
            continue
        offset = (window_end - person["start"] - timedelta(microseconds=1)) // timedelta(days=window_days)
        end_offset = (window_end - person["end"] - timedelta(microseconds=1)) // timedelta(days=window_days)
        if 0 <= offset <= prior_windows and offset == end_offset:
            windows[offset] += 1
    return {"state": "descriptive_only", "window_days": window_days, "observed": windows[0],
            "previous_windows": windows[1:], "historical_mean": sum(windows[1:]) / prior_windows,
            "limitation": "Equal reporting windows are descriptive; ascertainment and seasonality can differ."}


def comparison_study(study):
    unavailable = {"state": "unavailable", "reason": "A reviewed comparison design with complete denominators is required."}
    if not study or not study["complete"]:
        return unavailable
    a, b, c, d = [study[k] for k in ("exposed_ill", "exposed_well", "unexposed_ill", "unexposed_well")]
    if not (a + b and c + d and a + c and b + d):
        return {**unavailable, "reason": "The two-by-two table lacks a nonempty study margin."}
    table = [[a, b], [c, d]]

    def number(value):
        return float(value) if isfinite(value) else None

    def estimate(result, value, method):
        confidence = result.confidence_interval(confidence_level=0.95)
        return {"value": number(value), "confidence_95": [number(confidence.low), number(confidence.high)], "method": method}

    conditional = odds_ratio(table, kind="conditional")
    output = {
        "state": "computed", "design": study["design"], "table": table, "evidence_version_id": study["evidence_version_id"],
        "case_definition": study["case_definition"], "population": study["population"],
        "odds_ratio": estimate(conditional, conditional.statistic, "conditional exact"),
        "fisher_exact_two_sided_p": float(fisher_exact(table).pvalue),
        "limitation": "Estimates are associations. A null bound denotes an undefined or unbounded estimate.",
    }
    if study["design"] == "cohort":
        risk = relative_risk(a, a + b, c, c + d)
        output.update(attack_rates={"exposed": a / (a + b), "unexposed": c / (c + d)},
                      relative_risk=estimate(risk, risk.relative_risk, "Katz log interval"))
    else:
        output.update(attack_rates=None, relative_risk=None,
                      design_note="Sampling by case status does not supply risk denominators.")
    return output
