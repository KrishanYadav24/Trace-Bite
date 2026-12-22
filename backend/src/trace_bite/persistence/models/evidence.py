from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Identified, Record, Recorded, approximate_bounds, choices, reference


class Person(Identified, Record, Recorded, Base):
    __tablename__ = "persons"
    pseudonym: Mapped[str] = mapped_column(unique=True)


class Case(Identified, Record, Recorded, Base):
    __tablename__ = "cases"
    person_id: Mapped[UUID] = reference("persons.id")
    status: Mapped[str]
    __table_args__ = (choices("status", "symptomatic", "asymptomatic", "unknown"),)


class EvidenceSource(Identified, Record, Recorded, Base):
    __tablename__ = "evidence_sources"
    organisation_id: Mapped[UUID | None] = mapped_column(index=True)
    organisation_kind: Mapped[str | None]
    submitted_by: Mapped[UUID | None] = reference("users.id")
    kind: Mapped[str]
    external_ref: Mapped[str | None]
    raw_payload: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    private_object_key: Mapped[str | None] = mapped_column(unique=True)
    media_type: Mapped[str]
    __table_args__ = (
        choices("kind", "complaint", "hospital", "laboratory", "inspection", "registry", "simulated_feedback"),
        UniqueConstraint("organisation_id", "external_ref"),
        UniqueConstraint("id", "kind"),
        ForeignKeyConstraint(["organisation_id", "organisation_kind"], ["organisations.id", "organisations.kind"],
                             ondelete="RESTRICT", match="FULL"),
        CheckConstraint(
            "kind NOT IN ('hospital', 'laboratory') OR "
            "(organisation_kind IS NOT NULL AND organisation_kind = kind)", name="professional_source_org"
        ),
        CheckConstraint("(raw_payload IS NULL) <> (private_object_key IS NULL)", name="one_original"),
    )


class Evidence(Identified, Record, Base):
    __tablename__ = "evidence"
    source_id: Mapped[UUID] = reference("evidence_sources.id")
    case_id: Mapped[UUID | None] = reference("cases.id")
    category: Mapped[str]
    __table_args__ = (
        choices("category", "clinical", "exposure", "laboratory", "environmental", "traceback", "inspection"),
        UniqueConstraint("id", "source_id"),
    )


class EvidenceVersion(Identified, Record, Recorded, Base):
    __tablename__ = "evidence_versions"
    evidence_id: Mapped[UUID] = reference("evidence.id")
    version: Mapped[int]
    verification: Mapped[str]
    reviewed_by: Mapped[UUID | None] = reference("users.id")
    reason: Mapped[str]
    __table_args__ = (
        UniqueConstraint("evidence_id", "version"),
        choices("verification", "unverified", "verified", "rejected"),
        CheckConstraint("version > 0", name="positive_version"),
        CheckConstraint(
            "verification = 'unverified' OR reviewed_by IS NOT NULL", name="review_attribution"
        ),
    )


class FieldProvenance(Identified, Record, Base):
    __tablename__ = "field_provenance"
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    field_path: Mapped[str]
    locator_kind: Mapped[str]
    locator: Mapped[str]
    value_state: Mapped[str]
    raw_value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSONB(none_as_null=True))
    normalized_value: Mapped[dict | list | str | int | bool | None] = mapped_column(JSONB(none_as_null=True))
    transform_version: Mapped[str]
    __table_args__ = (
        UniqueConstraint("evidence_version_id", "field_path", "locator_kind", "locator"),
        choices("locator_kind", "json_pointer", "pdf_region", "text_lines", "manual_note"),
        choices("value_state", "known", "unknown", "missing"),
        CheckConstraint("(value_state = 'known') = (normalized_value IS NOT NULL)", name="normalized_presence"),
    )


class EvidenceIssue(Identified, Record, Recorded, Base):
    __tablename__ = "evidence_issues"
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    other_version_id: Mapped[UUID | None] = reference("evidence_versions.id")
    code: Mapped[str]
    detail: Mapped[str]
    __table_args__ = (
        choices("code", "missing", "unknown", "contradiction", "unresolved_reference", "invalid_date"),
        CheckConstraint(
            "(code <> 'contradiction' OR other_version_id IS NOT NULL) AND "
            "(other_version_id IS NULL OR other_version_id <> evidence_version_id)",
            name="contradiction_counterpart",
        ),
    )


class Complaint(Identified, Record, Base):
    __tablename__ = "complaints"
    source_id: Mapped[UUID] = mapped_column(unique=True)
    source_kind: Mapped[str] = mapped_column(server_default="complaint")
    case_id: Mapped[UUID] = reference("cases.id")
    others_ill: Mapped[str]
    status: Mapped[str]
    __table_args__ = (
        CheckConstraint("source_kind = 'complaint'", name="complaint_source"),
        ForeignKeyConstraint(["source_id", "source_kind"], ["evidence_sources.id", "evidence_sources.kind"], ondelete="RESTRICT"),
        choices("others_ill", "yes", "no", "unknown", "missing"),
        choices("status", "received", "in_review", "closed"),
    )


class Consent(Identified, Record, Recorded, Base):
    __tablename__ = "consent_events"
    complaint_id: Mapped[UUID] = reference("complaints.id")
    purpose: Mapped[str]
    decision: Mapped[str]
    notice_version: Mapped[str]
    __table_args__ = (
        choices("purpose", "approximate_device_location"),
        choices("decision", "granted", "denied", "withdrawn"),
        UniqueConstraint("id", "decision"),
    )


class DeviceLocation(Record, Base):
    __tablename__ = "device_location_hints"
    consent_id: Mapped[UUID] = mapped_column(primary_key=True)
    consent_decision: Mapped[str] = mapped_column(server_default="granted")
    latitude: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    longitude: Mapped[Decimal] = mapped_column(Numeric(5, 2))
    observed_at: Mapped[datetime]
    __table_args__ = (
        ForeignKeyConstraint(["consent_id", "consent_decision"], ["consent_events.id", "consent_events.decision"], ondelete="RESTRICT"),
        CheckConstraint("consent_decision = 'granted'", name="granted_only"),
        CheckConstraint("latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180", name="coordinates"),
    )


class Symptom(Identified, Record, Base):
    __tablename__ = "symptoms"
    name: Mapped[str] = mapped_column(unique=True)


class SymptomObservation(Identified, Record, Base):
    __tablename__ = "symptom_observations"
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    symptom_id: Mapped[UUID] = reference("symptoms.id")
    presence: Mapped[str]
    onset_start: Mapped[datetime | None]
    onset_end: Mapped[datetime | None]
    precision: Mapped[str]
    reported_timezone: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("evidence_version_id", "symptom_id"),
        choices("presence", "present", "absent", "unknown", "missing"),
        approximate_bounds("onset_start", "onset_end"),
        CheckConstraint("presence = 'present' OR onset_start IS NULL", name="onset_present_only"),
    )


class FoodExposure(Identified, Record, Base):
    __tablename__ = "food_exposures"
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    branch_id: Mapped[UUID | None] = reference("branches.id")
    food_item_id: Mapped[UUID | None] = mapped_column(index=True)
    venue_kind: Mapped[str]
    reported_food: Mapped[str | None]
    exposure_area: Mapped[str | None]
    consumed_start: Mapped[datetime | None]
    consumed_end: Mapped[datetime | None]
    precision: Mapped[str]
    reported_timezone: Mapped[str | None]
    __table_args__ = (
        choices("venue_kind", "registered_restaurant", "unregistered_restaurant", "home", "street_vendor", "other", "unknown"),
        ForeignKeyConstraint(["branch_id", "food_item_id"], ["food_items.branch_id", "food_items.id"], ondelete="RESTRICT"),
        CheckConstraint("food_item_id IS NULL OR branch_id IS NOT NULL", name="item_has_branch"),
        CheckConstraint("(venue_kind = 'registered_restaurant') = (branch_id IS NOT NULL)", name="venue_branch"),
        approximate_bounds("consumed_start", "consumed_end"),
        Index("ix_food_exposures_branch_time", "branch_id", "consumed_start"),
    )


class HospitalReport(Identified, Record, Base):
    __tablename__ = "hospital_reports"
    source_id: Mapped[UUID] = mapped_column(unique=True)
    source_kind: Mapped[str] = mapped_column(server_default="hospital")
    case_id: Mapped[UUID] = reference("cases.id")
    reported_at: Mapped[datetime | None]
    suspected_diagnosis: Mapped[str | None]
    __table_args__ = (
        CheckConstraint("source_kind = 'hospital'", name="hospital_source"),
        ForeignKeyConstraint(["source_id", "source_kind"], ["evidence_sources.id", "evidence_sources.kind"], ondelete="RESTRICT"),
    )


class LaboratoryReport(Identified, Record, Base):
    __tablename__ = "laboratory_reports"
    source_id: Mapped[UUID] = mapped_column(unique=True)
    source_kind: Mapped[str] = mapped_column(server_default="laboratory")
    reported_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("source_kind = 'laboratory'", name="lab_source"),
        ForeignKeyConstraint(["source_id", "source_kind"], ["evidence_sources.id", "evidence_sources.kind"], ondelete="RESTRICT"),
        UniqueConstraint("id", "source_id"),
    )


class LaboratorySample(Identified, Record, Base):
    __tablename__ = "laboratory_samples"
    organisation_id: Mapped[UUID] = mapped_column(index=True)
    organisation_kind: Mapped[str] = mapped_column(server_default="laboratory")
    sample_ref: Mapped[str]
    kind: Mapped[str]
    origin: Mapped[str | None]
    branch_id: Mapped[UUID | None] = reference("branches.id")
    batch_id: Mapped[UUID | None] = reference("product_batches.id")
    case_id: Mapped[UUID | None] = reference("cases.id")
    collected_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("organisation_id", "sample_ref"),
        choices("kind", "food", "clinical", "water", "environmental"),
        CheckConstraint("organisation_kind = 'laboratory'", name="sample_lab"),
        ForeignKeyConstraint(["organisation_id", "organisation_kind"], ["organisations.id", "organisations.kind"], ondelete="RESTRICT"),
    )


class TestResult(Identified, Record, Base):
    __tablename__ = "laboratory_test_results"
    __test__ = False
    report_id: Mapped[UUID] = reference("laboratory_reports.id")
    sample_id: Mapped[UUID] = reference("laboratory_samples.id")
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    test_ref: Mapped[str]
    method: Mapped[str | None]
    organism: Mapped[str | None]
    outcome: Mapped[str]
    __table_args__ = (
        UniqueConstraint("report_id", "sample_id", "test_ref", "evidence_version_id"),
        choices("outcome", "positive", "negative", "inconclusive", "pending", "unknown", "missing"),
    )


class DuplicateCaseMatch(Identified, Record, Recorded, Base):
    __tablename__ = "duplicate_case_matches"
    case_a_id: Mapped[UUID] = reference("cases.id")
    case_b_id: Mapped[UUID] = reference("cases.id")
    rationale: Mapped[str]
    __table_args__ = (
        UniqueConstraint("case_a_id", "case_b_id"),
        CheckConstraint("case_a_id < case_b_id", name="canonical_pair"),
        UniqueConstraint("id", "case_a_id", "case_b_id"),
    )


class DuplicateDecision(Identified, Record, Recorded, Base):
    __tablename__ = "duplicate_case_decisions"
    match_id: Mapped[UUID] = reference("duplicate_case_matches.id")
    revision: Mapped[int]
    reviewed_by: Mapped[UUID] = reference("users.id")
    decision: Mapped[str]
    reason: Mapped[str]
    keep_side: Mapped[str | None]
    __table_args__ = (
        UniqueConstraint("match_id", "revision"),
        CheckConstraint("revision > 0", name="positive_revision"),
        choices("decision", "merge", "separate", "defer"),
        choices("keep_side", "a", "b"),
        CheckConstraint("(decision = 'merge') = (keep_side IS NOT NULL)", name="merge_target"),
    )
