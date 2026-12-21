import csv
import json
from pathlib import Path

from database.seeds.seed import export_examples

ROOT = Path(__file__).resolve().parents[2]


def test_samples_are_reproducible_and_exclude_evaluator_labels(tmp_path):
    export_examples(tmp_path)
    for sample in ("complaints.csv", "professional_evidence.json"):
        assert (tmp_path / sample).read_text(encoding="utf-8") == (
            ROOT / "synthetic_datasets" / "scenarios" / sample
        ).read_text(encoding="utf-8")
    with (tmp_path / "complaints.csv").open(encoding="utf-8", newline="") as stream:
        complaints = list(csv.DictReader(stream))
    assert len(complaints) == len({row["complaint_id"] for row in complaints}) == 200
    assert {row["symptomatic"] for row in complaints} == {"True", "False"}
    assert {row["is_synthetic"] for row in complaints} == {"True"}
    professional = json.loads((tmp_path / "professional_evidence.json").read_text(encoding="utf-8"))
    assert professional["is_synthetic"]
    assert len(professional["records"]) == 23
    assert all(row["is_synthetic"] and "expected_behavior" not in row for row in professional["records"])
