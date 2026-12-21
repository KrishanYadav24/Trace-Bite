"""Protect recorded evidence and historical versions."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

APPEND_ONLY = (
    "branch_assessments", "recipe_versions", "recipe_ingredients", "branch_supplier_versions",
    "purchase_revisions", "delivery_revisions", "delivery_recipients",
    "evidence_sources", "evidence_versions", "field_provenance", "evidence_issues",
    "symptom_observations", "food_exposures", "hospital_reports", "laboratory_reports",
    "laboratory_test_results", "duplicate_case_decisions", "consent_events",
    "investigation_cases", "investigation_evidence", "analysis_runs", "run_cases", "run_evidence",
    "hypothesis_rankings", "hypothesis_evidence", "recommended_actions",
    "report_versions", "report_reviews", "report_delivery_events", "audit_events",
)


def upgrade():
    op.execute("""
        CREATE FUNCTION trace_bite_reject_history_change() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Append a revision instead of changing %', TG_TABLE_NAME
                USING ERRCODE = '23514';
        END;
        $$
    """)
    for table in APPEND_ONLY:
        op.execute(f"""
            CREATE TRIGGER preserve_history BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION trace_bite_reject_history_change()
        """)
    op.execute("""
        CREATE FUNCTION trace_bite_validate_report_predecessor() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.version > 1 AND NOT EXISTS (
                SELECT 1 FROM report_versions
                WHERE id = NEW.predecessor_id AND report_id = NEW.report_id
                  AND version = NEW.version - 1
            ) THEN
                RAISE EXCEPTION 'Report predecessor must be the preceding version'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER validate_report_predecessor BEFORE INSERT ON report_versions
        FOR EACH ROW EXECUTE FUNCTION trace_bite_validate_report_predecessor()
    """)
    op.execute("""
        CREATE FUNCTION trace_bite_validate_reviewer() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.decision = 'approved' AND EXISTS (
                SELECT 1 FROM report_versions WHERE id = NEW.version_id AND authored_by = NEW.reviewed_by
            ) THEN
                RAISE EXCEPTION 'A separate reviewer must approve the report' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER validate_report_reviewer BEFORE INSERT ON report_reviews
        FOR EACH ROW EXECUTE FUNCTION trace_bite_validate_reviewer()
    """)
    op.execute("""
        CREATE FUNCTION trace_bite_validate_lab_lineage() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM laboratory_reports AS lr
                JOIN evidence_sources AS original ON original.id = lr.source_id
                JOIN laboratory_samples AS sample ON sample.id = NEW.sample_id
                JOIN evidence AS fact ON fact.source_id = lr.source_id
                JOIN evidence_versions AS version ON version.evidence_id = fact.id
                WHERE lr.id = NEW.report_id AND version.id = NEW.evidence_version_id
                  AND original.organisation_id = sample.organisation_id
            ) THEN
                RAISE EXCEPTION 'Lab result must cite its own report source and a sample registered to that lab'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER validate_lab_lineage BEFORE INSERT ON laboratory_test_results
        FOR EACH ROW EXECUTE FUNCTION trace_bite_validate_lab_lineage()
    """)
    op.execute("""
        CREATE FUNCTION trace_bite_record_delivery_event() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                IF OLD.status = 'delivered'
                   OR ROW(OLD.id, OLD.version_id, OLD.recipient_id, OLD.recorded_at, OLD.is_synthetic)
                      IS DISTINCT FROM
                      ROW(NEW.id, NEW.version_id, NEW.recipient_id, NEW.recorded_at, NEW.is_synthetic)
                   OR (OLD.status = 'failed' AND NEW.status = 'delivered') THEN
                    RAISE EXCEPTION 'Invalid delivery transition or immutable delivery identity'
                        USING ERRCODE = '23514';
                END IF;
                IF OLD.status = NEW.status THEN
                    RETURN NEW;
                END IF;
            END IF;
            INSERT INTO report_delivery_events (id, delivery_id, status, is_synthetic)
            VALUES (gen_random_uuid(), NEW.id, NEW.status, NEW.is_synthetic);
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER record_delivery_event AFTER INSERT OR UPDATE ON report_deliveries
        FOR EACH ROW EXECUTE FUNCTION trace_bite_record_delivery_event()
    """)


def downgrade():
    op.execute("DROP TRIGGER record_delivery_event ON report_deliveries")
    op.execute("DROP FUNCTION trace_bite_record_delivery_event()")
    op.execute("DROP TRIGGER validate_lab_lineage ON laboratory_test_results")
    op.execute("DROP FUNCTION trace_bite_validate_lab_lineage()")
    op.execute("DROP TRIGGER validate_report_reviewer ON report_reviews")
    op.execute("DROP FUNCTION trace_bite_validate_reviewer()")
    op.execute("DROP TRIGGER validate_report_predecessor ON report_versions")
    op.execute("DROP FUNCTION trace_bite_validate_report_predecessor()")
    for table in reversed(APPEND_ONLY):
        op.execute(f"DROP TRIGGER preserve_history ON {table}")
    op.execute("DROP FUNCTION trace_bite_reject_history_change()")
