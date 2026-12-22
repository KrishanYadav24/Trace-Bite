"""Exact finite inference for separately specified and labelled experiments."""

from math import exp, fsum, isfinite, log


def probability_vector(values):
    if not values or any(not isfinite(value) or value < 0 or value > 1 for value in values):
        raise ValueError("Probabilities must be finite and in [0, 1].")
    if abs(fsum(values) - 1.0) > 1e-9:
        raise ValueError("Probabilities must sum to one.")


def categorical_update(prior, groups, observations):
    """Use one joint categorical observation per declared conditional-independence block.

    Groups are joint conditional tables keyed by block, state, and observed outcome.
    Omitted observations marginalize to one. Zero-prior or impossible states stay zero.
    """
    if not prior:
        raise ValueError("At least one mutually exclusive state is required.")
    probability_vector(list(prior.values()))
    if observations.keys() - groups.keys():
        raise ValueError("An observation has no declared likelihood table.")
    for group in groups.values():
        if group.keys() != prior.keys():
            raise ValueError("Every block must define every hypothesis state.")
        outcomes = next(iter(group.values())).keys()
        for values in group.values():
            if values.keys() != outcomes:
                raise ValueError("Each block needs a shared outcome vocabulary.")
            probability_vector(list(values.values()))
    logs = {}
    for state, probability in prior.items():
        factors = [probability]
        for block, observed in observations.items():
            if observed not in groups[block][state]:
                raise ValueError("An observed outcome is not in the likelihood table.")
            factors.append(groups[block][state][observed])
        logs[state] = fsum(log(value) for value in factors) if all(factors) else float("-inf")
    scale = max(logs.values())
    if not isfinite(scale):
        raise ValueError("The observations are impossible under all supplied states.")
    masses = {state: exp(value - scale) for state, value in logs.items()}
    total = fsum(masses.values())
    return {state: value / total for state, value in masses.items()}
