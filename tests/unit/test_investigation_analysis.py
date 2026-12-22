from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

from trace_bite.case_matching import canonical_cases, compare
from trace_bite.normalization import batch_reference, coordinates, interval, label, quantity, resolve_name, time_value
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
