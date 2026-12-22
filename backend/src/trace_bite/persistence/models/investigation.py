from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKeyConstraint, Index, Numeric, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, Identified, Record, Recorded, choices, reference


class Investigation(Identified, Record, Recorded, Base):
    __tablename__ = "investigations"
    title: Mapped[str]
    case_definition: Mapped[str]
    status: Mapped[str]
    __table_args__ = (choices("status", "candidate", "open", "closed"),)


class InvestigationAssignment(Record, Base):
    __tablename__ = "investigation_assignments"
    investigation_id: Mapped[UUID] = reference("investigations.id", primary_key=True, index=False)
    user_id: Mapped[UUID] = reference("users.id", primary_key=True)
    role_code: Mapped[str] = reference("roles.code", primary_key=True)


class InvestigationCase(Identified, Record, Recorded, Base):
    __tablename__ = "investigation_cases"
    investigation_id: Mapped[UUID] = reference("investigations.id")
    case_id: Mapped[UUID] = reference("cases.id")
    revision: Mapped[int]
    classification: Mapped[str]
    rationale: Mapped[str]
    __table_args__ = (
        UniqueConstraint("investigation_id", "case_id", "revision"),
        UniqueConstraint("investigation_id", "id"),
        CheckConstraint("revision > 0", name="positive_revision"),
        choices("classification", "affected", "unaffected_exposed", "excluded", "undetermined"),
    )


class InvestigationEvidence(Record, Recorded, Base):
    __tablename__ = "investigation_evidence"
    investigation_id: Mapped[UUID] = reference("investigations.id", primary_key=True, index=False)
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id", primary_key=True)
    linked_by: Mapped[UUID] = reference("users.id")
    reason: Mapped[str]


class IntegrationReview(Identified, Record, Recorded, Base):
    __tablename__ = "integration_reviews"

    investigation_id: Mapped[UUID] = reference("investigations.id")
    finding_key: Mapped[str]
    revision: Mapped[int]
    decision: Mapped[str]
    choice_id: Mapped[UUID | None]
    reason: Mapped[str]
    reviewed_by: Mapped[UUID] = reference("users.id")
    __table_args__ = (
        UniqueConstraint("investigation_id", "finding_key", "revision"),
        choices("decision", "retain_uncertainty", "resolved", "link_candidate"),
        CheckConstraint("revision > 0", name="positive_revision"),
        CheckConstraint("(decision = 'link_candidate') = (choice_id IS NOT NULL)", name="matching_choice"),
    )


class EvidenceRelationship(Identified, Record, Recorded, Base):
    __tablename__ = "evidence_relationships"

    investigation_id: Mapped[UUID] = reference("investigations.id")
    from_version_id: Mapped[UUID] = reference("evidence_versions.id")
    to_version_id: Mapped[UUID] = reference("evidence_versions.id")
    relationship: Mapped[str]
    reason: Mapped[str]
    attributed_by: Mapped[UUID] = reference("users.id")
    __table_args__ = (
        choices("relationship", "supports", "contradicts", "context"),
        UniqueConstraint("investigation_id", "from_version_id", "to_version_id", "relationship"),
        CheckConstraint("from_version_id <> to_version_id", name="distinct_evidence"),
    )


class ComparisonStudy(Identified, Record, Recorded, Base):
    __tablename__ = "comparison_studies"

    investigation_id: Mapped[UUID] = reference("investigations.id")
    evidence_version_id: Mapped[UUID] = reference("evidence_versions.id")
    recorded_by: Mapped[UUID] = reference("users.id")
    design: Mapped[str]
    population: Mapped[str]
    case_definition: Mapped[str]
    exposure_definition: Mapped[str]
    exposed_ill: Mapped[int]
    exposed_well: Mapped[int]
    unexposed_ill: Mapped[int]
    unexposed_well: Mapped[int]
    complete: Mapped[bool]
    __table_args__ = (
        choices("design", "cohort", "case_control"),
        CheckConstraint("least(exposed_ill, exposed_well, unexposed_ill, unexposed_well) >= 0", name="nonnegative_cells"),
    )


class CatalogRelease(Identified, Record, Recorded, Base):
    __tablename__ = "catalog_releases"
    version: Mapped[str] = mapped_column(unique=True)
    published_at: Mapped[datetime | None]


class ScientificReference(Identified, Record, Base):
    __tablename__ = "scientific_references"
    release_id: Mapped[UUID] = reference("catalog_releases.id")
    citation_key: Mapped[str]
    title: Mapped[str]
    source_url: Mapped[str]
    source_snapshot_at: Mapped[datetime]
    topic: Mapped[str] = mapped_column(index=True)
    agent: Mapped[str | None] = mapped_column(index=True)
    summary: Mapped[str]
    review_state: Mapped[str]
    reviewed_by: Mapped[UUID | None] = reference("users.id")
    __table_args__ = (
        UniqueConstraint("release_id", "citation_key"),
        choices("review_state", "pending", "approved", "rejected"),
        CheckConstraint("review_state = 'pending' OR reviewed_by IS NOT NULL", name="review_attribution"),
    )


class AnalysisRun(Identified, Record, Recorded, Base):
    __tablename__ = "analysis_runs"
    investigation_id: Mapped[UUID] = reference("investigations.id")
    catalog_release_id: Mapped[UUID] = reference("catalog_releases.id")
    run_number: Mapped[int]
    algorithm_version: Mapped[str]
    configuration: Mapped[dict] = mapped_column(JSONB)
    registry_manifest: Mapped[dict] = mapped_column(JSONB)
    outcome: Mapped[str]
    input_fingerprint: Mapped[str | None]
    result_snapshot: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    __table_args__ = (
        UniqueConstraint("investigation_id", "run_number"),
        UniqueConstraint("investigation_id", "id"),
        UniqueConstraint("investigation_id", "input_fingerprint"),
        CheckConstraint("run_number > 0", name="positive_run_number"),
        choices("outcome", "ranked", "insufficient_evidence", "cluster_not_supported"),
    )


class RunCase(Record, Base):
    __tablename__ = "run_cases"
    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    membership_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    investigation_id: Mapped[UUID]
    __table_args__ = (
        ForeignKeyConstraint(["investigation_id", "run_id"], ["analysis_runs.investigation_id", "analysis_runs.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["investigation_id", "membership_id"], ["investigation_cases.investigation_id", "investigation_cases.id"], ondelete="RESTRICT"),
    )


class RunEvidence(Record, Base):
    __tablename__ = "run_evidence"
    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_version_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    investigation_id: Mapped[UUID]
    __table_args__ = (
        ForeignKeyConstraint(["investigation_id", "run_id"], ["analysis_runs.investigation_id", "analysis_runs.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["investigation_id", "evidence_version_id"], ["investigation_evidence.investigation_id", "investigation_evidence.evidence_version_id"], ondelete="RESTRICT"),
    )


class Hypothesis(Identified, Record, Recorded, Base):
    __tablename__ = "contamination_hypotheses"
    investigation_id: Mapped[UUID] = reference("investigations.id")
    kind: Mapped[str]
    statement: Mapped[str]
    ingredient_id: Mapped[UUID | None] = reference("ingredients.id")
    batch_id: Mapped[UUID | None] = reference("product_batches.id")
    branch_id: Mapped[UUID | None] = reference("branches.id")
    __table_args__ = (
        UniqueConstraint("investigation_id", "id"),
        choices("kind", "ingredient", "shared_batch", "preparation", "water", "storage", "cross_contamination", "unrelated", "unknown",
                "pathogen", "food", "restaurant", "supplier", "multiple"),
    )


class HypothesisRanking(Record, Base):
    __tablename__ = "hypothesis_rankings"
    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    hypothesis_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    investigation_id: Mapped[UUID]
    rank: Mapped[int | None]
    posterior: Mapped[Decimal | None] = mapped_column(Numeric(7, 6))
    rationale: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(["investigation_id", "run_id"], ["analysis_runs.investigation_id", "analysis_runs.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["investigation_id", "hypothesis_id"], ["contamination_hypotheses.investigation_id", "contamination_hypotheses.id"], ondelete="RESTRICT"),
        CheckConstraint("rank IS NULL OR rank > 0", name="positive_rank"),
        CheckConstraint("posterior BETWEEN 0 AND 1", name="probability"),
    )


class HypothesisEvidence(Record, Base):
    __tablename__ = "hypothesis_evidence"
    run_id: Mapped[UUID] = mapped_column(primary_key=True)
    hypothesis_id: Mapped[UUID] = mapped_column(primary_key=True)
    evidence_version_id: Mapped[UUID] = mapped_column(primary_key=True, index=True)
    direction: Mapped[str]
    evidence_group: Mapped[str]
    rationale: Mapped[str]
    __table_args__ = (
        ForeignKeyConstraint(["run_id", "hypothesis_id"], ["hypothesis_rankings.run_id", "hypothesis_rankings.hypothesis_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["run_id", "evidence_version_id"], ["run_evidence.run_id", "run_evidence.evidence_version_id"], ondelete="RESTRICT"),
        choices("direction", "support", "contradict", "context"),
    )


class RecommendedAction(Identified, Record, Base):
    __tablename__ = "recommended_actions"
    run_id: Mapped[UUID] = reference("analysis_runs.id")
    priority: Mapped[int]
    objective: Mapped[str]
    kind: Mapped[str]
    feasibility: Mapped[str]
    rationale: Mapped[str]
    __table_args__ = (
        UniqueConstraint("run_id", "priority"),
        CheckConstraint("priority > 0", name="positive_priority"),
        choices("kind", "inspection", "records", "sampling", "laboratory_review"),
    )


class GovernmentReport(Identified, Record, Recorded, Base):
    __tablename__ = "government_reports"
    investigation_id: Mapped[UUID] = reference("investigations.id")
    title: Mapped[str]
    __table_args__ = (UniqueConstraint("investigation_id", "id"),)


class ReportVersion(Identified, Record, Recorded, Base):
    __tablename__ = "report_versions"
    report_id: Mapped[UUID] = mapped_column(index=True)
    investigation_id: Mapped[UUID]
    run_id: Mapped[UUID] = mapped_column(index=True)
    predecessor_id: Mapped[UUID | None] = mapped_column(index=True)
    version: Mapped[int]
    authored_by: Mapped[UUID] = reference("users.id")
    snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("report_id", "version"),
        UniqueConstraint("report_id", "id"),
        ForeignKeyConstraint(["investigation_id", "report_id"], ["government_reports.investigation_id", "government_reports.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["investigation_id", "run_id"], ["analysis_runs.investigation_id", "analysis_runs.id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["report_id", "predecessor_id"], ["report_versions.report_id", "report_versions.id"], ondelete="RESTRICT"),
        CheckConstraint(
            "(version = 1 AND predecessor_id IS NULL) OR (version > 1 AND predecessor_id IS NOT NULL AND predecessor_id <> id)",
            name="version_predecessor",
        ),
    )


class ReportReview(Record, Recorded, Base):
    __tablename__ = "report_reviews"
    version_id: Mapped[UUID] = reference("report_versions.id", primary_key=True, index=False)
    reviewed_by: Mapped[UUID] = reference("users.id")
    decision: Mapped[str]
    reason: Mapped[str]
    __table_args__ = (choices("decision", "approved", "returned"), UniqueConstraint("version_id", "decision"))


class ReportDelivery(Identified, Record, Recorded, Base):
    __tablename__ = "report_deliveries"
    version_id: Mapped[UUID] = mapped_column(index=True)
    approval_state: Mapped[str] = mapped_column(server_default="approved")
    recipient_id: Mapped[UUID] = mapped_column(index=True)
    recipient_kind: Mapped[str] = mapped_column(server_default="sandbox")
    status: Mapped[str]
    receipt_ref: Mapped[str | None] = mapped_column(unique=True)
    delivered_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("version_id", "recipient_id"),
        ForeignKeyConstraint(["version_id", "approval_state"], ["report_reviews.version_id", "report_reviews.decision"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["recipient_id", "recipient_kind"], ["organisations.id", "organisations.kind"], ondelete="RESTRICT"),
        CheckConstraint("approval_state = 'approved' AND recipient_kind = 'sandbox'", name="simulated_approved"),
        choices("status", "queued", "failed", "delivered"),
        CheckConstraint(
            "(status = 'delivered' AND receipt_ref IS NOT NULL AND delivered_at IS NOT NULL) OR "
            "(status <> 'delivered' AND receipt_ref IS NULL AND delivered_at IS NULL)", name="receipt_presence"
        ),
    )


class DeliveryEvent(Identified, Record, Recorded, Base):
    __tablename__ = "report_delivery_events"
    delivery_id: Mapped[UUID] = reference("report_deliveries.id")
    status: Mapped[str]
    safe_detail: Mapped[str | None]
    __table_args__ = (choices("status", "queued", "failed", "delivered"),)


class AuthorityEvidenceRequest(Identified, Record, Recorded, Base):
    __tablename__ = "authority_evidence_requests"

    delivery_id: Mapped[UUID] = reference("report_deliveries.id")
    requested_by: Mapped[UUID] = reference("users.id")
    kind: Mapped[str]
    summary: Mapped[str]
    request_key: Mapped[str]
    state: Mapped[str]
    __table_args__ = (
        UniqueConstraint("delivery_id", "request_key"),
        choices("kind", "records", "interviews", "laboratory", "inspection", "environmental"),
        choices("state", "open", "fulfilled"),
    )


class InvestigationFeedback(Identified, Record, Recorded, Base):
    __tablename__ = "investigation_feedback"

    investigation_id: Mapped[UUID] = reference("investigations.id")
    request_id: Mapped[UUID | None] = reference("authority_evidence_requests.id")
    submitted_version_id: Mapped[UUID] = reference("evidence_versions.id")
    accepted_version_id: Mapped[UUID | None] = reference("evidence_versions.id")
    submitted_by: Mapped[UUID] = reference("users.id")
    reviewed_by: Mapped[UUID | None] = reference("users.id")
    review_reason: Mapped[str | None]
    intake_fingerprint: Mapped[str]
    state: Mapped[str]
    __table_args__ = (
        UniqueConstraint("investigation_id", "intake_fingerprint"),
        choices("state", "pending", "accepted", "returned"),
        CheckConstraint("(state = 'accepted') = (accepted_version_id IS NOT NULL)", name="acceptance_reference"),
        CheckConstraint("(state = 'pending') = (reviewed_by IS NULL)", name="review_attribution"),
    )


class FeedbackReanalysis(Record, Recorded, Base):
    __tablename__ = "feedback_reanalyses"

    feedback_id: Mapped[UUID] = reference("investigation_feedback.id", primary_key=True, index=False)
    run_id: Mapped[UUID] = reference("analysis_runs.id")
    report_version_id: Mapped[UUID] = reference("report_versions.id")
    previous_version_id: Mapped[UUID | None] = reference("report_versions.id")
    difference: Mapped[dict] = mapped_column(JSONB)


class AuditEvent(Identified, Record, Recorded, Base):
    __tablename__ = "audit_events"
    actor_id: Mapped[UUID | None] = reference("users.id")
    action: Mapped[str]
    resource_type: Mapped[str]
    resource_id: Mapped[UUID]
    outcome: Mapped[str]
    request_ref: Mapped[str | None]
    __table_args__ = (
        choices("outcome", "allowed", "denied", "success", "failure"),
        Index("ix_audit_resource_history", "resource_type", "resource_id", "recorded_at"),
    )


class SeedRun(Record, Recorded, Base):
    __tablename__ = "seed_runs"
    version: Mapped[str] = mapped_column(primary_key=True)


class RecommendationDisposition(Record, Recorded, Base):
    __tablename__ = "recommendation_dispositions"
    run_id: Mapped[UUID] = reference("analysis_runs.id", primary_key=True, index=False)
    action_code: Mapped[str] = mapped_column(primary_key=True)
    state: Mapped[str]
    reason: Mapped[str]
    actor_id: Mapped[UUID] = reference("users.id")
    __table_args__ = (choices("state", "reviewed", "requested", "completed", "rejected"),)


class ReportAcknowledgement(Record, Recorded, Base):
    __tablename__ = "report_acknowledgements"
    delivery_id: Mapped[UUID] = reference("report_deliveries.id", primary_key=True, index=False)
    acknowledged_by: Mapped[UUID] = reference("users.id")


class ProfessionalEvidenceRequest(Identified, Record, Recorded, Base):
    __tablename__ = "professional_evidence_requests"
    investigation_id: Mapped[UUID] = reference("investigations.id")
    organisation_id: Mapped[UUID] = reference("organisations.id")
    requested_by: Mapped[UUID] = reference("users.id")
    summary: Mapped[str]
    response_submission_id: Mapped[UUID | None] = reference("professional_submissions.id")
    responded_at: Mapped[datetime | None]
    __table_args__ = (
        CheckConstraint("(response_submission_id IS NULL) = (responded_at IS NULL)", name="response_attribution"),
    )
