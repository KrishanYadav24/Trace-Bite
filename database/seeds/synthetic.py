"""Build deterministic operational evidence without reading evaluator labels."""

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid5

from trace_bite.persistence.models import evidence as e, investigation as i, registry as r

VERSION = "synthetic-v1"
BASE_TIME = datetime(2025, 6, 1, 12, tzinfo=timezone.utc)
INGREDIENTS = (
    "milk", "rice", "oats", "tomato", "spinach", "lemon", "potato", "corn",
    "carrot", "lentil", "yogurt", "butter", "wheat", "barley", "olive oil", "beans",
    "apple", "pear", "garlic", "onion", "pepper", "cucumber", "peas", "pumpkin",
    "chickpea", "broccoli", "basil", "sesame", "mushroom", "quinoa",
)


def day(offset):
    return BASE_TIME + timedelta(days=offset)


def fixture_id(model, key):
    return uuid5(NAMESPACE_URL, f"trace-bite/{VERSION}/{model.__tablename__}/{key}")


class Fixtures:
    def __init__(self):
        self.rows = defaultdict(list)
        self.complaint_sample = []
        self.professional_sample = []

    def add(self, model, key=None, **values):
        row = {"is_synthetic": True, **values}
        if "recorded_at" in model.__table__.c:
            row.setdefault("recorded_at", BASE_TIME)
        if key is not None:
            row["id"] = fixture_id(model, key)
        self.rows[model.__table__].append(row)
        return row.get("id")

    def source(self, key, kind, category, when, payload, *, org=None, case=None):
        source = self.add(
            e.EvidenceSource, key, organisation_id=org, organisation_kind=kind if org else None, kind=kind,
            external_ref=f"SYN-{key}", media_type="application/json",
            raw_payload={"is_synthetic": True, **payload}, recorded_at=when,
        )
        evidence = self.add(e.Evidence, key, source_id=source, category=category, case_id=case)
        version = self.add(
            e.EvidenceVersion, key, evidence_id=evidence, version=1, recorded_at=when,
            verification="unverified", reason="Synthetic intake",
        )
        return source, version

    def provenance(self, key, version, field, raw, state="known"):
        self.add(
            e.FieldProvenance, key, evidence_version_id=version, field_path=field,
            locator_kind="json_pointer", locator=field, raw_value=raw,
            normalized_value=raw if state == "known" else None, value_state=state,
            transform_version=VERSION,
        )


def build_registry(f):
    actor = f.add(r.User, "investigator", handle="synthetic-investigator")
    for code, label in (
        ("complainant", "Individual complainant"),
        ("restaurant_representative", "Restaurant representative"),
        ("supplier_representative", "Supplier representative"),
        ("hospital_representative", "Hospital representative"),
        ("laboratory_representative", "Laboratory representative"),
        ("investigator", "Platform investigator"),
        ("administrator", "Platform administrator"),
        ("reviewer", "Platform reviewer"),
        ("simulated_reviewer", "Simulated Government Reviewer (Academic)"),
    ):
        f.add(r.Role, code=code, label=label)
    f.add(r.UserRole, user_id=actor, role_code="investigator")

    def orgs(kind, count):
        org_ids = []
        for n in range(count):
            code = f"SYN-{kind.upper()}-{n + 1:02}"
            org_id = f.add(
                r.Organisation, code, code=code, kind=kind,
                name=f"Synthetic {kind.title()} {n + 1:02}",
            )
            representative = f.add(r.User, code, handle=f"{code.lower()}-representative")
            role = "simulated_reviewer" if kind == "sandbox" else f"{kind}_representative"
            f.add(
                r.Membership, code, organisation_id=org_id, user_id=representative,
                role_code=role, effective_from=day(-90), recorded_at=day(-90),
            )
            org_ids.append(org_id)
        return org_ids

    restaurants = [
        f.add(r.Restaurant, n, organisation_id=org)
        for n, org in enumerate(orgs("restaurant", 15))
    ]
    branches = [
        f.add(
            r.Branch, n, restaurant_id=restaurant, code="MAIN", name=f"Synthetic Branch {n + 1:02}",
            address=f"{n + 1} Fictional Loop, Model Borough",
            latitude=Decimal("0.01") * n, longitude=Decimal("0.02") * n,
        )
        for n, restaurant in enumerate(restaurants)
    ]
    f.add(
        r.Branch, "second", restaurant_id=restaurants[0], code="ANNEX",
        name="Synthetic Branch Annex", address="99 Fictional Loop, Model Borough",
        latitude=Decimal("0.11"), longitude=Decimal("0.12"),
    )
    suppliers = [
        f.add(r.Supplier, n, organisation_id=org, location=f"Fictional Depot {n + 1:02}")
        for n, org in enumerate(orgs("supplier", 10))
    ]
    hospitals = orgs("hospital", 3)
    labs = orgs("laboratory", 2)
    orgs("sandbox", 1)

    ingredients = [f.add(r.Ingredient, n, name=name) for n, name in enumerate(INGREDIENTS)]
    products = [
        f.add(r.SupplierProduct, n, supplier_id=suppliers[n % 10], ingredient_id=ingredient, code=f"P-{n:02}")
        for n, ingredient in enumerate(ingredients)
    ]
    alternative_milk = f.add(
        r.SupplierProduct, "replacement", supplier_id=suppliers[1], ingredient_id=ingredients[0], code="P-MILK-ALT"
    )
    batches = [
        f.add(
            r.ProductBatch, n, product_id=products[n % 30], label=f"LOT-{n:02}",
            origin=f"Fictional Origin {n % 10 + 1:02}" if n != 59 else None,
            origin_state="known" if n != 59 else "unknown",
        )
        for n in range(60)
    ]
    foods = []
    used_ingredients = {}
    for n in range(40):
        branch_no = n % 15
        food = f.add(r.FoodItem, n, branch_id=branches[branch_no], name=f"Synthetic Menu Item {n + 1:02}")
        foods.append(food)
        primary = 0 if n < 3 else n % 30
        secondary = 5 if n == 4 else (n + 6) % 30
        used_ingredients[n] = (primary, secondary)
        initial = f.add(
            r.RecipeVersion, f"{n}-1", food_item_id=food, revision=1, recorded_by=actor,
            effective_from=day(-90), effective_to=day(5) if n == 0 else None,
            recorded_at=day(-90), reason="Synthetic opening recipe",
        )
        for member in set(used_ingredients[n]):
            f.add(r.RecipeIngredient, recipe_version_id=initial, ingredient_id=ingredients[member])
    replacement_recipe = f.add(
        r.RecipeVersion, "0-2", food_item_id=foods[0], revision=2, recorded_by=actor,
        effective_from=day(5), recorded_at=day(5), reason="Synthetic menu revision",
    )
    for member in (0, 7):
        f.add(r.RecipeIngredient, recipe_version_id=replacement_recipe, ingredient_id=ingredients[member])

    for n, branch in enumerate(branches):
        for item in {ingredient for food_no, recipe in used_ingredients.items() if food_no % 15 == n for ingredient in recipe}:
            f.add(
                r.BranchSupplierVersion, f"{n}-{item}-1", branch_id=branch, product_id=products[item], revision=1,
                effective_from=day(-90), effective_to=day(5) if n == item == 0 else None,
                recorded_at=day(-90), state="active", recorded_by=actor, reason="Synthetic opening supplier",
            )
        for seq in range(2):
            f.add(
                r.BranchAssessment, f"{n}-inspection-{seq}", branch_id=branch, kind="inspection",
                observed_at=day(-25 + seq * 20), recorded_at=day(-25 + seq * 20),
                recorded_by=actor, summary="Synthetic routine inspection",
                verification="verified" if seq == 0 else "unverified", next_review_at=day(30 + seq * 20),
            )
    for kind in ("hygiene", "sanitation", "cleanliness", "storage", "preparation"):
        first = f.add(
            r.BranchAssessment, f"prep-{kind}-1", branch_id=branches[3], kind=kind,
            observed_at=day(3), recorded_at=day(3), recorded_by=actor,
            summary="Synthetic practice observation", verification="unverified",
        )
        f.add(
            r.BranchAssessment, f"prep-{kind}-2", branch_id=branches[3], kind=kind,
            supersedes_id=first, observed_at=day(10), recorded_at=day(11), recorded_by=actor,
            summary="Synthetic follow-up practice observation", verification="verified",
        )
    f.add(
        r.BranchSupplierVersion, "0-replacement", branch_id=branches[0], product_id=alternative_milk,
        revision=1, effective_from=day(5), recorded_at=day(5), state="active",
        recorded_by=actor, reason="Synthetic supplier change",
    )

    def deliver(number, product, batch, recipients, when, missing=()):
        delivery = f.add(r.Delivery, number, reference_code=f"SYN-DEL-{number:02}")
        revision = f.add(
            r.DeliveryRevision, number, delivery_id=delivery, revision=1, product_id=product,
            batch_id=batch, batch_state="known" if batch else "unknown",
            delivered_at=when, effective_from=when, recorded_at=when,
            recorded_by=actor, reason="Synthetic electronic waybill",
        )
        for branch_no in recipients:
            branch = branches[branch_no]
            order = None
            if branch_no not in missing:
                order = f.add(r.PurchaseOrder, f"{number}-{branch_no}", branch_id=branch, order_ref=f"SYN-PO-{number:02}")
                f.add(
                    r.PurchaseRevision, f"{number}-{branch_no}", order_id=order, revision=1,
                    product_id=product, quantity=10, unit="kg", effective_from=when - timedelta(days=1),
                    recorded_at=when - timedelta(days=1), recorded_by=actor, reason="Synthetic purchase",
                )
            f.add(
                r.DeliveryRecipient, delivery_revision_id=revision, branch_id=branch,
                purchase_order_id=order, purchase_link_state="known" if order else "missing",
                quantity=10, unit="kg",
            )

    deliver(0, products[0], batches[0], (0, 1, 2), day(-1))
    deliver(1, products[3], batches[3], (3,), day(5), missing=(3,))
    deliver(2, products[4], batches[4], (4,), day(19))
    deliver(3, products[5], batches[5], (4,), day(19), missing=(4,))
    deliver(4, products[19], None, (4,), day(19))
    deliver(5, alternative_milk, None, (0,), day(6))
    return actor, branches, foods, batches, hospitals, labs


def build_people(f, actor, branches, foods):
    symptom = f.add(e.Symptom, "nausea", name="nausea")
    windows = (30, 25, 25, 25, 15, 30, 50)
    investigation_ids = [
        f.add(
            i.Investigation, n, title=f"Synthetic Case Review {n + 1:02}", status="candidate",
            case_definition="Reported GI symptoms or recorded exposure in the review window",
        )
        for n in range(6)
    ]
    for investigation in investigation_ids:
        f.add(i.InvestigationAssignment, investigation_id=investigation, user_id=actor, role_code="investigator")

    cases_by_group = []
    number = 0
    for group, size in enumerate(windows):
        group_cases = []
        cases_by_group.append(group_cases)
        for offset in range(size):
            key = f"C{number:03}"
            number += 1
            person = f.add(e.Person, key, pseudonym=f"SYN-{key}")
            affected = offset % 5 < (3 if group < 4 else 2)
            case = f.add(e.Case, key, person_id=person, status="symptomatic" if affected else "asymptomatic")
            group_cases.append(case)
            if group < 6:
                consumed = day(group * 7 + offset % 2)
            else:
                consumed = day(45 + offset % 12)
            branch_no = offset % 3 if group == 0 else (3 if group == 1 else (4 if group == 3 else offset % 15))
            branch = branches[branch_no]
            food = foods[branch_no]
            venue = "registered_restaurant"
            area = f"Synthetic Area {branch_no + 1:02}"
            reported_food = f"Synthetic Menu Item {branch_no + 1:02}"
            if group == 2:
                branch = food = None
                venue, area, reported_food = "home", "Synthetic Canal District", "Drinking water"
            if group == 4:
                branch = food = area = reported_food = None
                venue, consumed = "unknown", None
            if group == 5 and offset % 3:
                consumed += timedelta(days=offset % 9)
            if group == 6 and offset % 4 == 0:
                branch = food = None
                venue = "street_vendor" if offset % 8 == 0 else "unregistered_restaurant"
                reported_food = "Synthetic snack"
            onset = consumed + timedelta(hours=9 + offset % 11) if consumed and affected else None
            received = (onset or consumed or day(group * 7 + 2)) + timedelta(days=1)
            source, version = f.source(
                key, "complaint", "exposure", received,
                {"food": reported_food, "venue": venue, "area": area,
                 "consumed_at": consumed.isoformat() if consumed else None,
                 "symptoms": ["nausea"] if affected else [],
                 "onset": onset.isoformat() if onset else ("unknown" if affected else None)},
                case=case,
            )
            complaint = f.add(
                e.Complaint, key, source_id=source, case_id=case, status="received",
                others_ill="unknown" if offset % 3 else "no",
            )
            f.add(
                e.FoodExposure, key, evidence_version_id=version, branch_id=branch, food_item_id=food,
                venue_kind=venue, reported_food=reported_food, exposure_area=area,
                consumed_start=consumed, consumed_end=consumed, precision="instant" if consumed else "unknown",
                reported_timezone="UTC" if consumed else None,
            )
            f.add(
                e.SymptomObservation, key, evidence_version_id=version, symptom_id=symptom,
                presence="present" if affected else "absent", onset_start=onset, onset_end=onset,
                precision="instant" if onset else ("unknown" if affected else "missing"),
                reported_timezone="UTC" if onset else None,
            )
            f.provenance(key, version, "/food", reported_food, "known" if reported_food else "missing")
            f.provenance(f"{key}-symptom", version, "/symptoms", ["nausea"] if affected else [])
            decision = "granted" if offset % 11 == 0 else "denied"
            consent = f.add(
                e.Consent, key, complaint_id=complaint, notice_version="synthetic-1",
                purpose="approximate_device_location", decision=decision, recorded_at=received,
            )
            if decision == "granted":
                f.add(e.DeviceLocation, consent_id=consent, latitude=Decimal("0.42"),
                      longitude=Decimal("0.38"), observed_at=received)
            if group < 6:
                f.add(
                    i.InvestigationCase, key, investigation_id=investigation_ids[group], case_id=case,
                    revision=1, rationale="Synthetic submitted status pending investigation",
                    classification="affected" if affected else ("unaffected_exposed" if consumed else "undetermined"),
                )
                f.add(i.InvestigationEvidence, investigation_id=investigation_ids[group],
                      evidence_version_id=version, linked_by=actor, reason="Synthetic triage link")
            f.complaint_sample.append({
                "is_synthetic": True, "complaint_id": str(complaint), "case_id": str(case),
                "symptomatic": affected, "venue_kind": venue, "reported_food": reported_food,
                "area": area, "consumed_at": consumed.isoformat() if consumed else None,
            })
    return cases_by_group, investigation_ids, symptom


def add_professional_evidence(f, actor, branches, batches, hospitals, labs, cases, investigations, symptom):
    def link(group, version):
        f.add(i.InvestigationEvidence, investigation_id=investigations[group], evidence_version_id=version,
              linked_by=actor, reason="Synthetic intake association")

    def hospital(case, group, key, hospital_no):
        onset = (day(group * 7) + timedelta(hours=9)) if group != 4 else None
        payload = {"symptoms": ["nausea"], "suspected_diagnosis": "Undifferentiated GI illness",
                   "onset": onset.isoformat() if onset else None}
        received = day(group * 7 + 3)
        source, version = f.source(key, "hospital", "clinical", received, payload,
                                   org=hospitals[hospital_no], case=case)
        f.add(
            e.HospitalReport, key, source_id=source, case_id=case,
            reported_at=received, suspected_diagnosis=payload["suspected_diagnosis"],
        )
        f.add(
            e.SymptomObservation, key, symptom_id=symptom, evidence_version_id=version,
            presence="present", onset_start=onset, onset_end=onset,
            precision="instant" if onset else "missing", reported_timezone="UTC" if onset else None,
        )
        f.provenance(key, version, "/onset", payload["onset"], "known" if onset else "missing")
        f.professional_sample.append({"is_synthetic": True, "source_id": str(source), "kind": "hospital", **payload})
        link(group, version)

    for group in range(6):
        hospital(cases[group][0], group, f"H{group:02}", group % 3)
        hospital(cases[group][1], group, f"H{group:02}-followup", (group + 1) % 3)

    for group in (0, 1, 5):
        key = f"repeat-{group}"
        original_key = f"C{sum(len(case_group) for case_group in cases[:group]):03}"
        duplicate_person = f.add(e.Person, key, pseudonym=f"SYN-{key}")
        duplicate_case = f.add(e.Case, key, person_id=duplicate_person, status="symptomatic")
        original = cases[group][0]
        original_source = next(
            row for row in f.rows[e.EvidenceSource.__table__] if row["external_ref"] == f"SYN-{original_key}"
        )
        payload = original_source["raw_payload"]
        source, version = f.source(key, "complaint", "exposure",
                                   original_source["recorded_at"] + timedelta(hours=4),
                                   payload, case=duplicate_case)
        f.add(e.Complaint, key, source_id=source, case_id=duplicate_case, status="in_review", others_ill="unknown")
        original_exposure = next(
            row for row in f.rows[e.FoodExposure.__table__] if row["id"] == fixture_id(e.FoodExposure, original_key)
        )
        same_exposure = {name: value for name, value in original_exposure.items()
                         if name not in {"id", "is_synthetic", "evidence_version_id"}}
        f.add(e.FoodExposure, key, evidence_version_id=version, **same_exposure)
        f.provenance(key, version, "/symptoms", payload["symptoms"])
        link(group, version)
        hospital(duplicate_case, group, f"H-repeat-{group}", group % 3)
        first, second = sorted((original, duplicate_case))
        match = f.add(e.DuplicateCaseMatch, key, case_a_id=first, case_b_id=second,
                      rationale="Synthetic overlapping meal, reported timing and symptom observations")
        if group == 5:
            f.add(
                e.DuplicateDecision, key, match_id=match, revision=1, decision="merge",
                keep_side="a" if original == first else "b", reviewed_by=actor,
                reason="Synthetic reviewer linked repeat intake to original episode",
            )

    def sample(key, kind, group, lab_no, *, branch=None, batch=None, case=None):
        return f.add(
            e.LaboratorySample, key, organisation_id=labs[lab_no], sample_ref=f"SYN-SAMPLE-{key}",
            kind=kind, origin=f"Synthetic sampling area {group + 1:02}",
            branch_id=branch, batch_id=batch, case_id=case, collected_at=day(group * 7 + 2),
        )

    def result(key, sample_id, group, lab_no, outcome, delay=0):
        payload = {"sample_ref": str(sample_id), "outcome": outcome, "method": "Synthetic panel"}
        received = day(group * 7 + 4 + delay)
        source, version = f.source(key, "laboratory", "laboratory", received, payload, org=labs[lab_no])
        report = f.add(e.LaboratoryReport, key, source_id=source, reported_at=received)
        f.add(
            e.TestResult, key, report_id=report, sample_id=sample_id, evidence_version_id=version,
            test_ref="SYN-PANEL", method="Synthetic panel", outcome=outcome,
        )
        f.provenance(key, version, "/outcome", outcome)
        f.professional_sample.append({"is_synthetic": True, "source_id": str(source), "kind": "laboratory", **payload})
        link(group, version)
        return version

    retained = sample("01", "food", 0, 0, branch=branches[1], batch=batches[0])
    positive = result("L01-a", retained, 0, 0, "positive")
    negative = result("L01-b", retained, 0, 0, "negative", delay=2)
    f.add(e.EvidenceIssue, "disagreement", evidence_version_id=negative, other_version_id=positive,
          code="contradiction", detail="Synthetic conflicting outcomes for the same retained sample and panel")
    result("L02", sample("02", "environmental", 1, 0, branch=branches[3]), 1, 0, "inconclusive")
    result("L03", sample("03", "water", 2, 1), 2, 1, "positive")
    result("L04", sample("04", "food", 3, 1, branch=branches[4], batch=batches[4]), 3, 1, "inconclusive")
    result("L05", sample("05", "food", 3, 1, branch=branches[4], batch=batches[5]), 3, 1, "positive")
    result("L06", sample("06", "clinical", 4, 0, case=cases[4][0]), 4, 0, "pending")
    result("L07", sample("07", "clinical", 5, 1, case=cases[5][0]), 5, 1, "negative")

    inspection_source, inspection = f.source(
        "practice-note", "inspection", "inspection", day(10),
        {"finding": "Meal service record and preparation log differ for the reviewed shift."},
    )
    f.provenance("practice-note", inspection, "/finding", "Meal service record and preparation log differ for the reviewed shift.")
    link(1, inspection)
    f.add(i.AuditEvent, "fixture", actor_id=actor, action="fixture_import", resource_type="evidence_source",
          resource_id=inspection_source, outcome="success")


def build_fixtures():
    fixtures = Fixtures()
    actor, branches, foods, batches, hospitals, labs = build_registry(fixtures)
    cases, investigations, symptom = build_people(fixtures, actor, branches, foods)
    add_professional_evidence(fixtures, actor, branches, batches, hospitals, labs, cases, investigations, symptom)
    release = fixtures.add(i.CatalogRelease, "sources", version="synthetic-reference-metadata-v1")
    fixtures.add(
        i.ScientificReference, "workflow", release_id=release,
        citation_key="cdc-investigation-steps", title="CDC outbreak investigation steps",
        source_url="https://www.cdc.gov/foodborne-outbreaks/outbreak-basics/investigation-steps.html",
        source_snapshot_at=day(0), topic="investigation workflow",
        summary="Synthetic catalog metadata example. Review the cited source before publication.",
        review_state="pending",
    )
    return fixtures
