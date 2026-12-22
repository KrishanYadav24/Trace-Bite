import pytest

from trace_bite.recommendations import expected_information_gain


def test_information_gain_for_explicit_probability_models():
    prior = {"first": 0.5, "second": 0.5}
    perfect = {"first": {"yes": 1.0, "no": 0.0}, "second": {"yes": 0.0, "no": 1.0}}
    independent = {state: {"yes": 0.3, "no": 0.7} for state in prior}
    assert expected_information_gain(prior, perfect) == pytest.approx(1.0)
    assert expected_information_gain(prior, independent) == pytest.approx(0.0)
    with pytest.raises(ValueError):
        expected_information_gain(prior, {"first": perfect["first"]})
