"""Decision-support actions derived from saved ranking gaps."""

from math import fsum, log2

from trace_bite.bayesian_reasoning import categorical_update, probability_vector


def expected_information_gain(prior, likelihoods):
    """Mutual information in bits for an externally justified outcome model."""
    probability_vector(list(prior.values()))
    if likelihoods.keys() != prior.keys():
        raise ValueError("Expected outcome likelihoods for every hypothesis state.")
    outcomes = next(iter(likelihoods.values())).keys()
    if not outcomes:
        raise ValueError("The action needs an outcome vocabulary.")
    for conditional in likelihoods.values():
        if conditional.keys() != outcomes:
            raise ValueError("The outcome vocabulary differs by hypothesis.")
        probability_vector(list(conditional.values()))

    def entropy(probabilities):
        return -fsum(probability * log2(probability) for probability in probabilities if probability > 0)

    uncertainty = entropy(prior.values())
    changes = []
    for outcome in outcomes:
        predictive = fsum(prior[state] * likelihoods[state][outcome] for state in prior)
        if predictive > 0:
            posterior = categorical_update(prior, {"action": likelihoods}, {"action": outcome})
            changes.append(predictive * entropy(posterior.values()))
    return max(0.0, uncertainty - fsum(changes))


def recommendations(result):
    hypotheses = result["hypotheses"]
    sources = [row for row in hypotheses if row["dimension"] == "source"]
    scoped = {row["kind"] for row in sources}
    gaps = {item["code"] for item in result.get("evidence_gaps", ())}
    actions = []

    def add(code, title, kind, reason, missing, target_kinds, stakeholder, usefulness,
            urgency, feasibility, cost, privacy, availability):
        targeted = [row for row in sources if row["kind"] in target_kinds]
        if not targeted:
            return
        # Deterministic qualitative priority. There are no action likelihood tables for this investigation.
        actions.append({
            "id": code, "action": title, "kind": kind, "reason": reason,
            "missing_evidence": missing, "hypothesis_ids": [row["id"] for row in targeted],
            "expected_usefulness": usefulness, "responsible_stakeholder": stakeholder,
            "urgency": urgency, "feasibility": feasibility, "estimated_cost": cost,
            "privacy": privacy, "availability": availability,
            "information_gain_bits": None, "prioritization": "qualitative_rules",
            "limitations": "Use authorised channels and independently verify collection, timing, and relevance.",
        })

    supply = {"food", "ingredient", "supplier", "shared_batch", "preparation", "unknown"}
    if {"missing_batch", "missing_delivery", "supplier_conflict"} & gaps or "shared_batch" in scoped:
        add("purchase_trace", "Obtain purchase invoices and reconcile batch numbers and delivery dates", "records",
            "The dated trace has unresolved links or competing supplier and ingredient explanations.",
            "Contemporaneous purchase invoices, lot identifiers and verified delivery records.",
            supply, "Investigator with restaurant and supplier records staff", "high", "prompt", "high", "low",
            "business records only", "verify existence")
    lab_gaps = any(
        signal["code"] in {"conflicting_sample", "incomplete_sample"} for candidate in hypotheses for signal in candidate["signals"]
    )
    if lab_gaps or result["outcome"] == "insufficient_evidence":
        add("lab_review", "Request relevant laboratory records and reconcile conflicting results", "laboratory_review",
            "An attributed finding could separate competing source explanations or clarify an existing result.",
            "Reviewed result, sample linkage, verification and collection context.",
            {"water","restaurant","ingredient","shared_batch","unknown","unrelated"},
            "Investigator with the authorised laboratory liaison", "high", "prompt", "moderate", "medium",
            "restricted source records", "verify existence")
    if "water" in scoped or result["outcome"] == "ranked":
        add("authority_sampling_review", "Ask the simulated authority to assess whether additional food or environmental evidence is warranted", "sampling",
            "A directly attributed observation may distinguish a food-supply explanation from a local or environmental alternative.",
            "Authority-approved sample evidence linked to the investigation, if feasible.",
            {"water","restaurant","ingredient","shared_batch","preparation","unknown"},
            "Authorised public-health authority", "conditional_high", "prompt", "authority_review", "higher",
            "site and sample records only", "requires authority assessment")
    add("interviews", "Collect targeted exposure histories, including unaffected exposed respondents", "records",
        "Comparable histories can distinguish common exposures, coincidental illnesses, and competing alternatives.",
        "Scoped exposure histories from affected and unaffected eligible participants, including timing and denominator coverage.",
        {"food","water","restaurant","multiple","unrelated","unknown"}, "Assigned investigative interview team",
        "high" if result["outcome"] != "ranked" else "moderate", "routine", "moderate", "medium",
        "minimum pseudonymous interview fields", "requires participation")
    if {"preparation", "storage", "cross_contamination"} & scoped:
        add("local_records", "Verify existing preparation, storage and inspection records", "inspection",
            "A local pathway and an incoming ingredient pathway can leave different records.",
            "Dated, reviewed inspection or preparation and storage documentation relevant to the reported exposure.",
            {"preparation","storage","cross_contamination","supplier","ingredient","restaurant"},
            "Assigned investigator and authorised site records liaison", "moderate", "routine", "moderate", "medium",
            "site records only", "verify existence")
    add("alternatives", "Review independent alternative exposure histories and unrelated illness", "records",
        "The current observations permit alternatives to a single common food source.",
        "Documented alternate exposures, reporting coverage and differences between case groups.",
        {"multiple","unrelated","unknown","water"}, "Assigned investigator",
        "moderate", "routine", "moderate", "medium", "minimum pseudonymous fields", "verify existence")
    usefulness_order = {"high": 0, "conditional_high": 1, "moderate": 2}
    feasibility_order = {"high": 0, "moderate": 1, "authority_review": 2}
    cost_order = {"low": 0, "medium": 1, "higher": 2}
    privacy_order = {"business records only": 0, "site records only": 0, "site and sample records only": 1}
    actions.sort(key=lambda item: (
        usefulness_order[item["expected_usefulness"]], item["urgency"] != "prompt",
        feasibility_order[item["feasibility"]], cost_order[item["estimated_cost"]],
        privacy_order.get(item["privacy"], 2), item["availability"] != "verify existence",
        -len(item["hypothesis_ids"]), item["id"],
    ))
    return [{"priority": position, **item} for position, item in enumerate(actions, 1)]
