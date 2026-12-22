from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from trace_bite.case_matching import canonical_cases, compare
from trace_bite.normalization import batch_reference, coordinates, interval, label, quantity, resolve_name, time_value
from trace_bite.outbreak_analysis import comparison_study, exposure_intervals, historical_comparison, patient_profiles
from trace_bite.trace_registry import applicable


def test_original_and_normalized_names_quantities_and_times():
    assert label("  Diarrhea ", "symptom") == {"raw": "  Diarrhea ", "normalized": "diarrhoea", "state": "known"}
    assert label("Yoghurt", "ingredient")["normalized"] == "yogurt"
    assert quantity("1.25", "kilograms")["normalized"] == {"quantity": "1250.00", "unit": "g"}
    assert quantity("1", "crate")["state"] == "unknown_unit"
    assert coordinates(92, 120)["state"] == "invalid"
    assert time_value("2025-06-02T11:30:00+05:30") == datetime(2025, 6, 2, 6, tzinfo=timezone.utc)
    assert time_value("2025-11-02T01:30:00", "America/New_York") is None
    assert time_value("2025-02-30T01:00:00Z") is None
    assert interval(None, None, "unknown")["state"] == "unknown"
    assert interval(None, None, "missing")["state"] == "missing"


def test_candidates_never_auto_resolve_similar_establishments_or_unscoped_batch():
    same = [("one", ["Harbor Kitchen"]), ("two", ["Harbor Kitchen"])]
    assert resolve_name("Harbor Kitchen", same)["id"] is None
    assert resolve_name("Harbour Kitchen", [same[0]])["state"] == "ambiguous"
    rows = [{"id":"one","label":"LOT-12","product_id":"p1","supplier_id":"s1"},
            {"id":"two","label":"LOT-12","product_id":"p2","supplier_id":"s2"}]
    assert batch_reference("LOT-12", rows)["id"] is None
    assert batch_reference("LOT-12", rows, supplier_id="s2")["id"] == "two"


def test_matching_against_held_out_labelled_examples():
    path = Path(__file__).resolve().parents[2] / "synthetic_datasets/expected_results/integration_matching_labels.json"
    fixtures = json.loads(path.read_text(encoding="utf-8"))
    observed = []
    for fixture in fixtures:
        for side in ("left", "right"):
            fixture[side]["symptoms"] = set(fixture[side]["symptoms"])
        observed.append((fixture["id"], compare(fixture["left"], fixture["right"])[0], fixture["expected"]))
    assert len(observed) == 7
    assert all(result == expected for _, result, expected in observed), observed
    assert canonical_cases(["a","b","c"], [("a","b","a"),("b","c","a")]) == {"a":["a","b","c"]}


def test_historical_boundaries_keep_both_possible_recipe_versions():
    def when(day):
        return datetime(2025, 6, day, tzinfo=timezone.utc)
    before = SimpleNamespace(id=1, revision=1, effective_from=when(1), effective_to=when(4), recorded_at=when(1))
    after = SimpleNamespace(id=2, revision=2, effective_from=when(4), effective_to=None, recorded_at=when(4))
    assert applicable([before, after], when(4), when(4)) == [after]
    assert applicable([before, after], when(2), when(5)) == [before, after]


def test_study_ratios_and_design_guard():
    study = {"design":"cohort","evidence_version_id":"synthetic-study","case_definition":"Regression fixture",
             "population":"Documented complete synthetic roster","complete":True,
             "exposed_ill":20,"exposed_well":30,"unexposed_ill":10,"unexposed_well":40}
    result = comparison_study(study)
    assert result["attack_rates"] == {"exposed":0.4,"unexposed":0.2}
    assert result["relative_risk"]["value"] == pytest.approx(2)
    assert 0 < result["fisher_exact_two_sided_p"] < 1
    assert result["odds_ratio"]["confidence_95"][0] is not None
    controls = comparison_study({**study,"design":"case_control"})
    assert controls["relative_risk"] is None and controls["attack_rates"] is None
    assert comparison_study(None)["state"] == comparison_study({**study,"complete":False})["state"] == "unavailable"
    assert historical_comparison({}, datetime.now(timezone.utc), 7, 4, None)["state"] == "unavailable"


def test_historical_comparison_uses_equal_windows_only():
    end = datetime(2025, 7, 1, tzinfo=timezone.utc)
    points = {str(days): {"affected":True,"start":end-timedelta(days=days),"end":end-timedelta(days=days)}
              for days in (1,2,8,22)}
    result = historical_comparison(points,end,7,3,end-timedelta(days=28))
    assert result["observed"] == 2
    assert result["previous_windows"] == [1,0,1]
    assert result["historical_mean"] == pytest.approx(2/3)


def test_earliest_symptom_onset_can_differ_across_symptoms():
    observations = [{"symptom":{"normalized":name},"status":"present","onset":interval(when,when,"instant")}
                    for name, when in (("nausea","2025-06-02T06:00:00Z"),("fever","2025-06-02T11:00:00Z"))]
    source = {"classification":"affected","status":"symptomatic","observations":observations,"exposures":[],
              "evidence_version_ids":[]}
    profile = patient_profiles(SimpleNamespace(groups={"a":["a"]},cases={"a":source}))["a"]
    assert profile["start"].hour == 6 and not profile["timing_conflict"]


def test_timing_returns_competing_compatible_references_and_unresolved_exposures():
    exposed = interval("2025-06-02T00:00:00Z", "2025-06-02T03:00:00Z", "range")
    profile = {"id":"a","affected":True,"symptoms":{"nausea","vomiting"},
               "start":time_value("2025-06-02T14:00:00Z"),"end":time_value("2025-06-02T15:00:00Z"),
               "exposures":[{"id":"meal","evidence_version_id":"case-evidence","timing":exposed},
                            {"id":"unknown","evidence_version_id":"case-evidence","timing":interval(None,None,"unknown")}]}
    dated, missing = exposure_intervals({"a":profile})["exposures"]
    assert (dated["lower_hours"],dated["upper_hours"]) == (11,15)
    assert len(dated["references"]) > 1
    assert any(item["profile_id"] == "norovirus" and
               any(window["compatibility"]=="overlap" for window in item["interval_comparison"]) for item in dated["references"])
    assert missing["state"] == "unknown"
