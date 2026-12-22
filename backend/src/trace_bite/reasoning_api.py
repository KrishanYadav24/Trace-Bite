from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import select

from trace_bite.api import Input
from trace_bite.investigation_api import Analyst, get_investigation, log_read
from trace_bite.persistence.models.investigation import AnalysisRun
from trace_bite.reasoning_runs import run_view, save_run
from trace_bite.security import Database

router = APIRouter(prefix="/api/v1/investigations", tags=["Hypothesis reasoning"])


class RunInput(Input):
    as_of: AwareDatetime | None = None
    study_id: UUID | None = None
    lookback_days: int = Field(default=30, ge=1, le=180)


@router.post("/{investigation_id}/hypothesis-runs", status_code=201)
def run_hypotheses(investigation_id: UUID, data: RunInput, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id, lock=True)
    row, reused = save_run(db, root, actor, analysis_time=data.as_of, study_id=data.study_id, lookback_days=data.lookback_days)
    result = {**run_view(row), "reused": reused}
    log_read(db, actor, root, "reasoning.reuse_run" if reused else "reasoning.create_run")
    return result


@router.get("/{investigation_id}/hypothesis-runs")
def list_hypothesis_runs(investigation_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    rows = db.scalars(select(AnalysisRun).where(AnalysisRun.investigation_id == root.id,
                                               AnalysisRun.result_snapshot.is_not(None))
                      .order_by(AnalysisRun.run_number.desc()).limit(50)).all()
    result = [{"id": row.id, "number": row.run_number, "created_at": row.recorded_at,
               "outcome": row.outcome, "model_version": row.algorithm_version} for row in rows]
    log_read(db, actor, root, "reasoning.list_runs")
    return {"items": result}


@router.get("/{investigation_id}/hypothesis-runs/{run_id}")
def get_hypothesis_run(investigation_id: UUID, run_id: UUID, db: Database, actor: Analyst):
    root = get_investigation(db, actor, investigation_id)
    row = find_run(db, root.id, run_id)
    result = run_view(row)
    log_read(db, actor, root, "reasoning.read_run")
    return result


def find_run(db, investigation_id, run_id):
    row = db.scalar(select(AnalysisRun).where(AnalysisRun.id == run_id, AnalysisRun.investigation_id == investigation_id,
                                             AnalysisRun.result_snapshot.is_not(None)))
    if not row:
        raise HTTPException(404, "Hypothesis run was not found.")
    return row
