"""Privacy-preserving aggregates frozen with each analysis run."""

from collections import Counter, defaultdict
from uuid import UUID

from trace_bite.outbreak_analysis import descriptive


COMMON_SYMPTOMS = {"diarrhoea", "vomiting", "nausea", "fever", "abdominal cramps", "headache", "fatigue",
                   "chills", "bloody diarrhoea", "muscle aches", "dehydration"}


def investigation_statistics(scope, profiles):
    """Aggregate by case group, with no device location or free-text identifiers."""
    data = descriptive(profiles)
    symptoms = Counter()
    for person in profiles.values():
        if person["affected"]:
            symptoms.update({key if key in COMMON_SYMPTOMS else "Other reported symptoms" for key in person["symptoms"]})
    data["symptom_frequencies"] = dict(symptoms)
    food_groups, branch_groups, geography = defaultdict(set), defaultdict(set), defaultdict(set)
    timeline = Counter()
    paths = {}
    for key, person in profiles.items():
        if not person["affected"]:
            continue
        for meal in person["exposures"]:
            branch = meal["branch_details"]
            food = next((entry for entry in scope.registry.foods.get(meal["branch"]["id"], ())
                         if str(entry.id) == meal["food"]["id"]), None)
            # Only registry-labelled food names enter the report. Unresolved text is retained in scoped evidence.
            label = food.name if food is not None else "Unresolved food"
            if food is not None and not scope.investigation.is_synthetic:
                label = "Food " + meal["food"]["id"][:8]
            food_groups[label].add(key)
            timing = meal["timing"]
            day = timing["start"].date().isoformat() if timing["state"] == "known" and timing["start"].date() == timing["end"].date() else "Unknown or range"
            timeline[day] += 1
            if branch:
                site = branch["name"] if scope.investigation.is_synthetic else "Branch " + branch["id"][:8]
                branch_groups[site].add(key)
                coordinates = (branch.get("coordinates") or {}).get("normalized") or {}
                if coordinates.get("latitude") is not None and coordinates.get("longitude") is not None:
                    geography[(round(float(coordinates["latitude"]), 1), round(float(coordinates["longitude"]), 1))].add(key)
            else:
                branch_groups["Unresolved establishment"].add(key)
            for recipe in meal["recipes"]:
                for item in recipe["ingredients"]:
                    for delivery in item["deliveries"]:
                        path_key = (recipe["id"], item["id"], delivery["id"])
                        if path_key not in paths:
                            paths[path_key] = {
                                "food": label, "restaurant": site if branch else "Unresolved",
                                "food_id": meal["food"]["id"], "branch_id": branch["id"] if branch else None,
                                "ingredient_id": item["id"], "supplier_id": delivery["supplier_id"], "batch_id": delivery["batch_id"],
                                "recipe_revision_id": recipe["id"], "ingredient": item["name"]["raw"] if scope.investigation.is_synthetic else "Ingredient " + item["id"][:8],
                                "supplier": delivery["supplier"] if scope.investigation.is_synthetic else "Supplier " + delivery["supplier_id"][:8],
                                "batch": (delivery["batch"] if scope.investigation.is_synthetic else "Batch " + delivery["batch_id"][:8]) if delivery["batch_id"] else "Unknown batch",
                                "delivery_revision_id": delivery["id"], "evidence_version_ids": set(),
                                "relationship": "Candidate ingredient use",
                            }
                        paths[path_key]["evidence_version_ids"].add(meal["evidence_version_id"])
    data["food_exposure_frequencies"] = {key: len(values) for key, values in sorted(food_groups.items())}
    data["restaurant_exposure_frequencies"] = {key: len(values) for key, values in sorted(branch_groups.items())}
    data["exposure_timeline"] = dict(sorted(timeline.items()))
    data["geography"] = [{"latitude": lat, "longitude": lon, "case_groups": len(values)}
                         for (lat, lon), values in sorted(geography.items()) if len(values) >= 3]
    data["geography_note"] = "Rounded restaurant exposure locations, cells with at least three affected case groups. Counts may overlap."
    data["supply_chain"] = [{**value, "evidence_version_ids": sorted(value["evidence_version_ids"])}
                            for _, value in sorted(paths.items())]
    data["laboratory_findings"] = [{
        "evidence_version_id": row["evidence_version_id"], "sample_type": row["sample_type"], "outcome": row["outcome"],
        "verification": scope.history[UUID(row["evidence_version_id"])]["verification"],
        "batch_reference": row["batch_id"], "branch_reference": row["branch_id"],
    } for row in scope.lab_results]
    data["evidence_appendix"] = [{"version_id": str(key), "source_kind": scope.history[key]["source"]["kind"],
                                 "verification": scope.history[key]["verification"], "version": scope.history[key]["version"]}
                                for key in sorted(scope.current)]
    return data
