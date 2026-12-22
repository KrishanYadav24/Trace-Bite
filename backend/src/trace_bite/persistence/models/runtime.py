from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Identified, Record, Recorded, choices, reference


class Credential(Base):
    __tablename__ = "credentials"

    user_id: Mapped[UUID] = reference("users.id", primary_key=True, index=False)
    password_hash: Mapped[str]


class StaffSession(Base):
    __tablename__ = "staff_sessions"

    token_digest: Mapped[str] = mapped_column(primary_key=True)
    csrf_token: Mapped[str]
    user_id: Mapped[UUID] = reference("users.id")
    organisation_id: Mapped[UUID | None] = reference("organisations.id")
    expires_at: Mapped[datetime] = mapped_column(index=True)


class PrivateUpload(Identified, Record, Recorded, Base):
    __tablename__ = "private_uploads"

    user_id: Mapped[UUID | None] = reference("users.id")
    organisation_id: Mapped[UUID | None] = reference("organisations.id")
    purpose: Mapped[str]
    storage_key: Mapped[str] = mapped_column(unique=True)
    media_type: Mapped[str]
    size_bytes: Mapped[int]
    __table_args__ = (
        choices("purpose", "hospital", "laboratory", "purchase", "supplier_support", "complaint"),
        CheckConstraint("size_bytes > 0", name="positive_size"),
    )


class OrganisationApplication(Identified, Record, Recorded, Base):
    __tablename__ = "organisation_applications"

    name: Mapped[str]
    kind: Mapped[str]
    locality: Mapped[str]
    contact: Mapped[str]
    state: Mapped[str]
    __table_args__ = (
        choices("kind", "restaurant", "supplier", "hospital", "laboratory"),
        choices("state", "pending", "closed"),
    )


class RegistryDocument(Identified, Record, Recorded, Base):
    __tablename__ = "registry_documents"

    upload_id: Mapped[UUID] = mapped_column(unique=True)
    purchase_id: Mapped[UUID | None] = reference("purchase_orders.id")
    product_id: Mapped[UUID | None] = reference("supplier_products.id")
    __table_args__ = (
        ForeignKeyConstraint(["upload_id"], ["private_uploads.id"], ondelete="RESTRICT"),
        CheckConstraint("(purchase_id IS NULL) <> (product_id IS NULL)", name="one_target"),
    )


class RestaurantReceipt(Identified, Record, Recorded, Base):
    __tablename__ = "restaurant_receipts"

    branch_id: Mapped[UUID] = reference("branches.id")
    product_id: Mapped[UUID] = reference("supplier_products.id")
    batch_id: Mapped[UUID | None] = mapped_column(index=True)
    received_at: Mapped[datetime]
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit: Mapped[str]
    recorded_by: Mapped[UUID] = reference("users.id")
    __table_args__ = (
        ForeignKeyConstraint(["product_id", "batch_id"], ["product_batches.product_id", "product_batches.id"], ondelete="RESTRICT"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )


class ComplaintSession(Base):
    __tablename__ = "complaint_sessions"

    token_digest: Mapped[str] = mapped_column(primary_key=True)
    csrf_token: Mapped[str]
    complaint_id: Mapped[UUID | None] = reference("complaints.id")
    expires_at: Mapped[datetime] = mapped_column(index=True)


class ComplaintTracking(Record, Base):
    __tablename__ = "complaint_tracking"

    complaint_id: Mapped[UUID] = reference("complaints.id", primary_key=True, index=False)
    secret_digest: Mapped[str]
    intake_digest: Mapped[str]
    idempotency_key: Mapped[UUID]
    payload_digest: Mapped[str]
    upload_id: Mapped[UUID | None]
    __table_args__ = (
        UniqueConstraint("intake_digest", "idempotency_key"),
        ForeignKeyConstraint(["upload_id"], ["private_uploads.id"], ondelete="RESTRICT"),
    )


class ComplaintFollowUp(Identified, Record, Recorded, Base):
    __tablename__ = "complaint_followups"

    complaint_id: Mapped[UUID] = reference("complaints.id")
    investigation_id: Mapped[UUID] = reference("investigations.id")
    created_by: Mapped[UUID] = reference("users.id")
    prompt: Mapped[str]
    answer: Mapped[str | None]
    answered_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("(answer IS NULL) = (answered_at IS NULL)", name="answer_time"),
    )


class Advisory(Identified, Record, Recorded, Base):
    __tablename__ = "advisories"

    title: Mapped[str]
    summary: Mapped[str]
    source_url: Mapped[str]
    published_by: Mapped[UUID] = reference("users.id")
    valid_from: Mapped[datetime]
    valid_to: Mapped[datetime | None]
    withdrawn_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("valid_from < valid_to", name="valid_interval"),
    )


class ProfessionalSubmission(Identified, Record, Recorded, Base):
    __tablename__ = "professional_submissions"

    organisation_id: Mapped[UUID] = reference("organisations.id")
    source_id: Mapped[UUID] = mapped_column(unique=True)
    evidence_id: Mapped[UUID | None] = reference("evidence.id")
    kind: Mapped[str]
    payload_digest: Mapped[str]
    state: Mapped[str]
    __table_args__ = (
        choices("kind", "hospital", "laboratory"),
        choices("state", "needs_review", "accepted", "returned"),
        UniqueConstraint("organisation_id", "kind", "payload_digest"),
        ForeignKeyConstraint(["source_id", "kind"], ["evidence_sources.id", "evidence_sources.kind"], ondelete="RESTRICT"),
    )


class ProfessionalDraft(Identified, Record, Recorded, Base):
    __tablename__ = "professional_drafts"

    submission_id: Mapped[UUID] = reference("professional_submissions.id")
    version: Mapped[int]
    actor_id: Mapped[UUID | None] = reference("users.id")
    fields: Mapped[dict] = mapped_column(JSONB)
    locators: Mapped[dict] = mapped_column(JSONB)
    flags: Mapped[list] = mapped_column(JSONB)
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("submission_id", "version"),
        CheckConstraint("version > 0", name="positive_version"),
    )
