"""Make decision, relationship and study records append-only."""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

TABLES = ("integration_reviews", "evidence_relationships", "comparison_studies")


def upgrade():
    for table in TABLES:
        op.execute(f"""
            CREATE TRIGGER preserve_history BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION trace_bite_reject_history_change()
        """)


def downgrade():
    for table in TABLES:
        op.execute(f"DROP TRIGGER preserve_history ON {table}")
