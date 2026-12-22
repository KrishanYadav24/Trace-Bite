import os
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from database.seeds.seed import seed
from database.seeds.synthetic import day, fixture_id
from trace_bite.persistence.models import evidence as e, investigation as i, registry as r


@pytest.fixture(scope="module")
def engine():
    url = os.environ.get("TRACE_BITE_DATABASE_URL")
    if not url:
        pytest.skip("Set TRACE_BITE_DATABASE_URL to an isolated migrated PostgreSQL database.")
    instance = create_engine(url)
    try:
        seed(instance)
        yield instance
    finally:
        instance.dispose()


@pytest.fixture
def db(engine):
    with engine.connect() as connection, connection.begin() as transaction:
        yield connection
        transaction.rollback()


def rejected(db, statement, **params):
    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text(statement), params)


def test_seed_counts_labels_and_idempotency(engine, db):
    from trace_bite.persistence.models import Base

    for table, expected in (
        ("restaurants", 15), ("branches", 16), ("suppliers", 10), ("food_items", 40),
        ("ingredients", 30), ("product_batches", 60), ("complaints", 203), ("investigations", 6),
        ("hospital_reports", 15), ("laboratory_reports", 8),
    ):
        assert db.scalar(text(f"SELECT count(*) FROM {table}")) == expected
    assert db.execute(text("""
        SELECT kind, count(*) FROM organisations WHERE kind IN ('hospital', 'laboratory')
        GROUP BY kind ORDER BY kind
    """)).all() == [("hospital", 3), ("laboratory", 2)]
    for table in Base.metadata.sorted_tables:
        if "is_synthetic" in table.c:
            assert not db.scalar(text(f"SELECT EXISTS (SELECT 1 FROM {table.name} WHERE NOT is_synthetic)"))
    assert not seed(engine)


def test_ground_truth_and_rankings_are_absent(db):
    assert db.scalar(text("SELECT count(*) FROM hypothesis_rankings")) == 0
    assert db.scalar(text("SELECT count(*) FROM government_reports")) == 0
    assert not db.scalar(text("""
        SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_schema = 'public'
                       AND (table_name LIKE '%truth%' OR table_name LIKE '%expected%'))
    """))


def test_branch_identity_and_org_type(db):
    rejected(db, """
        INSERT INTO branches (id, restaurant_id, code, name, address, latitude, longitude)
        SELECT :id, restaurant_id, code, 'Duplicate', address, latitude, longitude
        FROM branches WHERE id = :branch
    """, id=uuid4(), branch=fixture_id(r.Branch, 0))
    rejected(db, """
        INSERT INTO restaurants (id, organisation_id)
        SELECT :id, id FROM organisations WHERE kind = 'hospital' LIMIT 1
    """, id=uuid4())


def test_historical_recipes_and_supplier_replacement(db):
    recipe_at = text("""
        SELECT rv.revision, array_agg(g.name ORDER BY g.name)
        FROM recipe_versions rv JOIN recipe_ingredients ri ON ri.recipe_version_id = rv.id
        JOIN ingredients g ON g.id = ri.ingredient_id
        WHERE rv.food_item_id = :food AND rv.recorded_at <= :known_at
          AND rv.effective_from <= :when AND (rv.effective_to IS NULL OR rv.effective_to > :when)
        GROUP BY rv.id ORDER BY rv.recorded_at DESC, rv.revision DESC LIMIT 1
    """)
    food = fixture_id(r.FoodItem, 0)
    assert db.execute(recipe_at, {"food": food, "when": day(0), "known_at": day(30)}).one() == (1, ["milk", "potato"])
    assert db.execute(recipe_at, {"food": food, "when": day(6), "known_at": day(30)}).one() == (2, ["corn", "milk"])
    supplier_at = text("""
        SELECT sp.supplier_id FROM branch_supplier_versions bv
        JOIN supplier_products sp ON sp.id = bv.product_id
        WHERE bv.branch_id = :branch AND sp.ingredient_id = :ingredient
          AND bv.effective_from <= :when AND (bv.effective_to IS NULL OR bv.effective_to > :when)
          AND bv.state = 'active'
    """)
    for offset, supplier in ((0, 0), (6, 1)):
        assert db.scalar(supplier_at, {"branch": fixture_id(r.Branch, 0),
                         "ingredient": fixture_id(r.Ingredient, 0), "when": day(offset)}) == fixture_id(r.Supplier, supplier)
    assert db.scalar(text("""
        SELECT count(*) FROM branch_assessments WHERE branch_id = :branch AND kind = 'inspection'
    """), {"branch": fixture_id(r.Branch, 3)}) == 2
    rejected(db, "UPDATE recipe_versions SET reason = 'overwritten' WHERE food_item_id = :food", food=food)


def test_batch_trace_and_purchase_gap(db):
    assert db.scalar(text("""
        SELECT count(DISTINCT dr.branch_id) FROM delivery_recipients dr
        JOIN delivery_revisions v ON dr.delivery_revision_id = v.id
        WHERE v.batch_id = :batch
    """), {"batch": fixture_id(r.ProductBatch, 0)}) == 3
    assert db.scalar(text("""
        SELECT b.origin FROM delivery_recipients dr JOIN delivery_revisions v ON dr.delivery_revision_id = v.id
        JOIN product_batches b ON b.id = v.batch_id
        WHERE dr.branch_id = :branch AND b.id = :batch
    """), {"branch": fixture_id(r.Branch, 1), "batch": fixture_id(r.ProductBatch, 0)}) == "Fictional Origin 01"
    assert db.scalar(text("""
        SELECT count(*) FROM delivery_recipients WHERE purchase_order_id IS NULL AND purchase_link_state = 'missing'
    """)) == 2
    rejected(db, """
        INSERT INTO delivery_revisions
        (id, delivery_id, revision, product_id, batch_id, batch_state, delivered_at, effective_from, recorded_by, reason)
        VALUES (:id, :delivery, 2, :product, :batch, 'known', :at, :at, :actor, 'fixture')
    """, id=uuid4(), delivery=fixture_id(r.Delivery, 0), product=fixture_id(r.SupplierProduct, 1),
             batch=fixture_id(r.ProductBatch, 0), at=day(1), actor=fixture_id(r.User, "investigator"))


def test_conflicting_results_and_field_provenance_are_retained(db):
    assert set(db.scalars(text("SELECT DISTINCT outcome FROM laboratory_test_results"))) == {
        "positive", "negative", "inconclusive", "pending",
    }
    assert db.execute(text("""
        SELECT l.outcome, r.outcome, lp.locator, rp.locator
        FROM evidence_issues x
        JOIN laboratory_test_results l ON l.evidence_version_id = x.evidence_version_id
        JOIN laboratory_test_results r ON r.evidence_version_id = x.other_version_id
        JOIN field_provenance lp ON lp.evidence_version_id = l.evidence_version_id
        JOIN field_provenance rp ON rp.evidence_version_id = r.evidence_version_id
        WHERE x.code = 'contradiction' AND l.sample_id = r.sample_id
    """)).one() == ("negative", "positive", "/outcome", "/outcome")
    rejected(db, "DELETE FROM evidence_versions WHERE id = :id", id=fixture_id(e.EvidenceVersion, "L01-a"))
    rejected(db, """
        INSERT INTO laboratory_test_results (id, report_id, sample_id, evidence_version_id, test_ref, outcome)
        VALUES (:id, :report, :sample, :version, 'Wrong source', 'negative')
    """, id=uuid4(), report=fixture_id(e.LaboratoryReport, "L01-a"),
             sample=fixture_id(e.LaboratorySample, "01"), version=fixture_id(e.EvidenceVersion, "L01-b"))


def test_corrections_append_and_unknown_is_distinct_from_absent(db):
    original = fixture_id(e.Evidence, "C000")
    db.execute(text("""
        INSERT INTO evidence_versions (id, evidence_id, version, verification, reason, is_synthetic)
        VALUES (:id, :original, 2, 'unverified', 'Synthetic revision test', true)
    """), {"id": uuid4(), "original": original})
    assert db.scalars(text("SELECT version FROM evidence_versions WHERE evidence_id = :id ORDER BY version"),
                      {"id": original}).all() == [1, 2]
    assert db.scalar(text("SELECT count(*) FROM symptom_observations WHERE presence = 'absent'")) > 0
    assert db.scalar(text("SELECT count(*) FROM symptom_observations WHERE presence = 'present' AND precision = 'unknown'")) > 0
    rejected(db, """
        INSERT INTO food_exposures (id,evidence_version_id,venue_kind,consumed_start,consumed_end,precision)
        VALUES (:id,:version,'unknown',:late,:early,'range')
    """, id=uuid4(), version=fixture_id(e.EvidenceVersion, "C000"), late=day(2), early=day(1))


def test_duplicate_pair_is_ordered_and_raw_reports_remain(db):
    first, second = db.execute(text("SELECT case_a_id, case_b_id FROM duplicate_case_matches LIMIT 1")).one()
    rejected(db, """
        INSERT INTO duplicate_case_matches (id,case_a_id,case_b_id,rationale) VALUES (:id,:second,:first,'Reversed')
    """, id=uuid4(), first=first, second=second)
    assert db.scalar(text("SELECT count(*) FROM duplicate_case_matches")) == 3
    assert db.scalar(text("SELECT count(*) FROM duplicate_case_decisions WHERE decision = 'merge'")) == 1
    assert db.scalar(text("SELECT count(*) FROM hospital_reports WHERE source_id = :id"),
                     {"id": fixture_id(e.EvidenceSource, "H-repeat-5")}) == 1


def test_location_requires_granted_consent(db):
    assert db.scalar(text("SELECT count(*) FROM device_location_hints")) > 0
    denied = db.scalar(text("SELECT id FROM consent_events WHERE decision = 'denied' LIMIT 1"))
    rejected(db, """
        INSERT INTO device_location_hints (consent_id,latitude,longitude,observed_at)
        VALUES (:consent,0.1,0.1,:at)
    """, consent=denied, at=day(1))


def test_snapshots_and_reviewed_sandbox_deliveries(db):
    investigation = fixture_id(i.Investigation, 0)
    another = fixture_id(i.Investigation, 1)
    release = fixture_id(i.CatalogRelease, "sources")
    actor, reviewer, run, report, version = fixture_id(r.User, "investigator"), uuid4(), uuid4(), uuid4(), uuid4()
    db.execute(text("INSERT INTO users (id,handle) VALUES (:id,'synthetic-test-reviewer')"), {"id": reviewer})
    db.execute(text("""
        INSERT INTO analysis_runs (id, investigation_id, catalog_release_id, run_number, algorithm_version,
                                   configuration, registry_manifest, outcome)
        VALUES (:id,:investigation,:release,1,'fixture','{}','{}','insufficient_evidence')
    """), {"id": run, "investigation": investigation, "release": release})
    rejected(db, """
        INSERT INTO run_evidence (run_id,evidence_version_id,investigation_id) VALUES (:run,:evidence,:investigation)
    """, run=run, evidence=fixture_id(e.EvidenceVersion, "C030"), investigation=another)
    db.execute(text("INSERT INTO government_reports (id,investigation_id,title) VALUES (:id,:inv,'Synthetic')"),
               {"id": report, "inv": investigation})
    values = {"id": version, "report": report, "inv": investigation, "run": run, "actor": actor}
    db.execute(text("""
        INSERT INTO report_versions (id,report_id,investigation_id,run_id,version,authored_by,snapshot)
        VALUES (:id,:report,:inv,:run,1,:actor,'{}')
    """), values)
    insert_review = """
        INSERT INTO report_reviews (version_id,reviewed_by,decision,reason) VALUES (:id,:reviewer,'approved','Test')
    """
    rejected(db, insert_review, id=version, reviewer=actor)
    delivery = """
        INSERT INTO report_deliveries (id,version_id,recipient_id,status) VALUES (:id,:version,:recipient,'queued')
    """
    recipient = db.scalar(text("SELECT id FROM organisations WHERE kind = 'sandbox'"))
    rejected(db, delivery, id=uuid4(), version=version, recipient=recipient)
    db.execute(text(insert_review), {"id": version, "reviewer": reviewer})
    delivery_id = uuid4()
    db.execute(text(delivery), {"id": delivery_id, "version": version, "recipient": recipient})
    rejected(db, delivery, id=uuid4(), version=version,
             recipient=fixture_id(r.Organisation, "SYN-HOSPITAL-01"))
    rejected(db, "UPDATE report_versions SET snapshot = '{}' WHERE id = :id", id=version)
    db.execute(text("""
        UPDATE report_deliveries SET status = 'delivered', receipt_ref = 'SYN-TEST-RECEIPT',
                                     delivered_at = now() WHERE id = :id
    """), {"id": delivery_id})
    assert sorted(db.scalars(text("SELECT status FROM report_delivery_events WHERE delivery_id = :id"),
                             {"id": delivery_id})) == ["delivered", "queued"]
    rejected(db, "UPDATE report_deliveries SET receipt_ref = 'changed' WHERE id = :id", id=delivery_id)
