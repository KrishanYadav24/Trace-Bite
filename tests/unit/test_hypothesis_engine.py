import pytest

from trace_bite.bayesian_reasoning import categorical_update
from trace_bite.hypothesis_engine import Candidate, group_points, review_labs


def test_experimental_bayesian_update_marginalizes_missing_blocks():
    prior = {"fixture-a": 0.5, "fixture-b": 0.5}
    groups = {
        "joint_clinical_observation": {
            "fixture-a": {"compatible": 0.8, "other": 0.2},
            "fixture-b": {"compatible": 0.2, "other": 0.8},
        },
        "external_source_link": {
            "fixture-a": {"linked": 0.4, "no_link": 0.6},
            "fixture-b": {"linked": 0.6, "no_link": 0.4},
        },
    }
    assert categorical_update(prior, groups, {}) == pytest.approx(prior)
    result = categorical_update(prior, groups, {"joint_clinical_observation": "compatible"})
    assert result == pytest.approx({"fixture-a": 0.8, "fixture-b": 0.2})
    with pytest.raises(ValueError, match="likelihood table"):
        categorical_update(prior, groups, {"duplicated_unmodelled_report": "compatible"})


def test_correlated_clinical_observations_cannot_be_added_independently():
    candidate = Candidate("pathogen", "fixture", "Synthetic profile")
    candidate.add("compatible_syndrome", "clinical", "Timing and symptoms together", ["complaint-1"])
    candidate.add("compatible_food", "clinical", "Another contextual clue", ["complaint-1"])
    candidate.add("reviewed_laboratory_positive", "clinical_laboratory", "Same clinical episode", ["lab-1"])
    candidate.add("reviewed_laboratory_positive", "clinical_laboratory", "Repeat observation", ["lab-1"])
    assert group_points(candidate) == {"clinical_laboratory": 5}


def test_specimen_conflict_is_neutral_and_a_negative_finding_has_limited_weight():
    candidate = Candidate("shared_batch", "lot", "Synthetic lot")
    candidate.add("specific_batch", "exposure", "Recorded delivery paths", ["receipt"])
    positive = {"sample_id": "same-specimen", "batch_id": "lot", "outcome": "positive", "evidence_version_id": "v1"}
    negative = {**positive, "outcome": "negative", "evidence_version_id": "v2"}
    review_labs(candidate, [positive, negative], {"v1": "verified", "v2": "verified"}, None)
    assert group_points(candidate) == {"exposure": 3, "laboratory": 0}
    assert candidate.signals[-1].conflict_ids == ["v1", "v2"]
    other = Candidate("shared_batch", "lot", "Synthetic lot")
    other.add("specific_batch", "exposure", "Recorded delivery paths", ["receipt"])
    review_labs(other, [negative], {"v2": "verified"}, None)
    assert sum(group_points(other).values()) == 2
