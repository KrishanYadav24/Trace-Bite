"""Load the synthetic dataset or regenerate the public fixture samples."""

import argparse
import csv
import json
import os
from collections import defaultdict
from pathlib import Path

from sqlalchemy import create_engine, insert, select, text

from trace_bite.persistence.models import Base
from trace_bite.persistence.models.investigation import SeedRun

from .synthetic import VERSION, build_fixtures


def seed(engine):
    if engine.dialect.name != "postgresql":
        raise ValueError("The seed requires PostgreSQL.")
    with engine.begin() as connection:
        connection.execute(text("SELECT pg_advisory_xact_lock(594202501)"))
        if connection.scalar(select(SeedRun.version).where(SeedRun.version == VERSION)):
            return False
        for table in Base.metadata.sorted_tables:
            if connection.scalar(select(1).select_from(table).limit(1)):
                raise ValueError("Initial seed requires an empty, migrated fixture database.")
        fixtures = build_fixtures()
        for table in Base.metadata.sorted_tables:
            groups = defaultdict(list)
            for row in fixtures.rows[table]:
                groups[tuple(sorted(row))].append(row)
            for rows in groups.values():
                connection.execute(insert(table), rows)
        connection.execute(insert(SeedRun.__table__).values(version=VERSION, is_synthetic=True))
    return True


def export_examples(directory):
    directory.mkdir(parents=True, exist_ok=True)
    fixtures = build_fixtures()
    with (directory / "complaints.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(fixtures.complaint_sample[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(fixtures.complaint_sample)
    (directory / "professional_evidence.json").write_text(
        json.dumps({"is_synthetic": True, "records": fixtures.professional_sample}, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export-samples", type=Path,
                        help="Write CSV and JSON samples without connecting to the database.")
    args = parser.parse_args()
    if args.export_samples:
        export_examples(args.export_samples)
        return
    engine = create_engine(os.environ["TRACE_BITE_DATABASE_URL"])
    try:
        loaded = seed(engine)
    finally:
        engine.dispose()
    print(f"{VERSION} {'loaded' if loaded else 'already present'}")


if __name__ == "__main__":
    main()
