"""Add staff credentials, revocable sessions and private file metadata."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "credentials",
        sa.Column("user_id", sa.Uuid, nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.PrimaryKeyConstraint("user_id", name="pk_credentials"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_credentials_user_id_users", ondelete="RESTRICT"),
    )
    op.create_table(
        "staff_sessions",
        sa.Column("token_digest", sa.Text, nullable=False),
        sa.Column("csrf_token", sa.Text, nullable=False),
        sa.Column("user_id", sa.Uuid, nullable=False),
        sa.Column("organisation_id", sa.Uuid),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("token_digest", name="pk_staff_sessions"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_staff_sessions_user_id_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], name="fk_staff_sessions_organisation_id_organisations", ondelete="RESTRICT"),
    )
    for field in ("user_id", "organisation_id", "expires_at"):
        op.create_index(f"ix_staff_sessions_{field}", "staff_sessions", [field])
    op.create_table(
        "private_uploads",
        sa.Column("id", sa.Uuid, nullable=False),
        sa.Column("is_synthetic", sa.Boolean, server_default=sa.false(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("user_id", sa.Uuid),
        sa.Column("organisation_id", sa.Uuid),
        sa.Column("purpose", sa.Text, nullable=False),
        sa.Column("storage_key", sa.Text, nullable=False),
        sa.Column("media_type", sa.Text, nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_private_uploads"),
        sa.UniqueConstraint("storage_key", name="uq_private_uploads_storage_key"),
        sa.CheckConstraint("purpose IN ('hospital', 'laboratory', 'purchase', 'supplier_support', 'complaint')", name="ck_private_uploads_purpose_allowed"),
        sa.CheckConstraint("size_bytes > 0", name="ck_private_uploads_positive_size"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_private_uploads_user_id_users", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["organisation_id"], ["organisations.id"], name="fk_private_uploads_organisation_id_organisations", ondelete="RESTRICT"),
    )
    for field in ("user_id", "organisation_id"):
        op.create_index(f"ix_private_uploads_{field}", "private_uploads", [field])


def downgrade():
    for table in ("private_uploads", "staff_sessions", "credentials"):
        op.drop_table(table)
