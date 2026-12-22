"""Explainable identity comparisons. Review decisions alone join distinct held cases."""

from collections import defaultdict

from trace_bite.normalization import time_value


def overlap(left, right, *, hours):
    a, b = time_value(left), time_value(right)
    return a is not None and b is not None and abs((a - b).total_seconds()) <= hours * 3600


def compare(left, right):
    if left["id"] == right["id"]:
        return "confirmed_match", ["same canonical case ID"]
    reasons = []
    same_person = left["person_id"] == right["person_id"]
    if same_person:
        reasons.append("same scoped pseudonymous person")
    times = any(overlap(a, b, hours=24) for a in left["onsets"] for b in right["onsets"])
    if times:
        reasons.append("onset observations within one day")
    symptoms = left["symptoms"] & right["symptoms"]
    if symptoms:
        reasons.append("overlapping reported symptoms")
    shared_exposure = any(
        a["branch"] and a["branch"] == b["branch"] and overlap(a["start"], b["start"], hours=2)
        and (not a["food"] or not b["food"] or a["food"] == b["food"])
        for a in left["exposures"] for b in right["exposures"]
    )
    if shared_exposure:
        reasons.append("same branch and compatible meal timing")
    possible = (same_person and (shared_exposure or times)) or (shared_exposure and len(symptoms) >= 1)
    return ("possible_match" if possible else "distinct_record"), reasons


def canonical_cases(case_ids, reviewed_pairs):
    """Collapse only reviewed merges. Chained merges use a stable selected representative."""
    parents = {key: key for key in case_ids}

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    for first, second, keep in reviewed_pairs:
        if first in parents and second in parents:
            if keep == "a":
                parents[root(second)] = root(first)
            elif keep == "b":
                parents[root(first)] = root(second)
    groups = defaultdict(list)
    for key in sorted(parents):
        groups[root(key)].append(key)
    return dict(groups)
