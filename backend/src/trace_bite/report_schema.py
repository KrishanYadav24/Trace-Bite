"""Validated export envelope. Legacy report snapshots remain exportable."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ReportSnapshot(BaseModel):
    model_config = ConfigDict(extra="allow")
    schema_version: int | None = None
    audience: Literal["simulated_academic_authority"]
    label: str
    run_number: int
    model_version: str
    catalog_version: str
    outcome: str
    affected_case_groups: int = Field(ge=0)
    candidate_cluster_count: int = Field(ge=0)
    hypotheses: list[dict]
    recommendations: list[dict]
    scientific_references: list[dict]
    limitations: list[str]


class ReportExport(BaseModel):
    id: UUID
    report_id: UUID
    run_id: UUID
    investigation_id: UUID
    version: int = Field(ge=1)
    predecessor_id: UUID | None
    review: Literal["draft", "approved", "returned"]
    created_at: datetime
    snapshot: ReportSnapshot
