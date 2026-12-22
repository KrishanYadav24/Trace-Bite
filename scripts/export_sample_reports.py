"""Export synthetic report samples from an isolated seeded database without persisting runs."""

import argparse
import json
import os
from pathlib import Path

from fastapi.encoders import jsonable_encoder
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from database.seeds.seed import seed
from trace_bite.persistence.models import investigation as i, registry as r
from trace_bite.reasoning_runs import save_run
from trace_bite.report_feedback import create_report_version, report_summary
from trace_bite.report_pdf import report_pdf
from trace_bite.report_schema import ReportExport
from trace_bite.security import Principal


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("output/pdf"))
    args = parser.parse_args()
    engine = create_engine(os.environ["TRACE_BITE_DATABASE_URL"])
    seed(engine)
    args.output.mkdir(parents=True, exist_ok=True)
    with Session(engine) as db:
        actor = db.scalar(select(r.User).where(r.User.handle == "synthetic-investigator", r.User.is_synthetic.is_(True)))
        principal = Principal(actor.id, None, ("investigator",), "", True)
        for number, root in enumerate(db.scalars(select(i.Investigation).where(
                i.Investigation.is_synthetic.is_(True)).order_by(i.Investigation.title).limit(2)), 1):
            run, _ = save_run(db, root, principal)
            version, _ = create_report_version(db, root, principal, run)
            report = jsonable_encoder({**report_summary(db, version, include_snapshot=True),
                                       "investigation_id": root.id, "created_at": version.recorded_at})
            ReportExport.model_validate(report)
            path = args.output / f"synthetic-investigation-{number}"
            path.with_suffix(".json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            path.with_suffix(".pdf").write_bytes(report_pdf(report))
        db.rollback()
    engine.dispose()


if __name__ == "__main__":
    main()
