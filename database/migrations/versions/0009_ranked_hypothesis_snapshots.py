"""Persist immutable model results and recognize competing candidate types."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

OLD_KINDS = "'ingredient', 'shared_batch', 'preparation', 'water', 'storage', 'cross_contamination', 'unrelated', 'unknown'"
NEW_KINDS = OLD_KINDS + ", 'pathogen', 'food', 'restaurant', 'supplier', 'multiple'"
CONSTRAINT = "ck_contamination_hypotheses_kind_allowed"


def upgrade():
    op.add_column("analysis_runs", sa.Column("input_fingerprint", sa.Text()))
    op.add_column("analysis_runs", sa.Column("result_snapshot", JSONB(none_as_null=True)))
    op.create_unique_constraint(
        "uq_analysis_runs_investigation_id_input_fingerprint", "analysis_runs", ["investigation_id", "input_fingerprint"],
    )
    op.drop_constraint(op.f(CONSTRAINT), "contamination_hypotheses", type_="check")
    op.create_check_constraint(op.f(CONSTRAINT), "contamination_hypotheses", f"kind IN ({NEW_KINDS})")


def downgrade():
    op.drop_constraint(op.f(CONSTRAINT), "contamination_hypotheses", type_="check")
    op.execute(f"UPDATE contamination_hypotheses SET kind = 'unknown' WHERE kind NOT IN ({OLD_KINDS})")
    op.create_check_constraint(op.f(CONSTRAINT), "contamination_hypotheses", f"kind IN ({OLD_KINDS})")
    op.drop_constraint("uq_analysis_runs_investigation_id_input_fingerprint", "analysis_runs", type_="unique")
    op.drop_column("analysis_runs", "result_snapshot")
    op.drop_column("analysis_runs", "input_fingerprint")
