import json
from pathlib import Path

from trace_bite.extraction import extract, isolated_extract

DATASET = Path(__file__).resolve().parents[2] / "synthetic_datasets"


def test_manually_labelled_professional_extraction():
    labels = json.loads((DATASET / "expected_results/professional_extraction_labels.json").read_text(encoding="utf-8"))
    mime = {".json": "application/json", ".csv": "text/csv", ".pdf": "application/pdf"}
    correct = total = 0
    for name, expected in labels["documents"].items():
        path = DATASET / "professional_examples" / name
        result = isolated_extract(expected["kind"], mime[path.suffix], path.read_bytes())
        for field, target in expected["fields"].items():
            total += 1
            correct += result["fields"][field] == target
        if path.suffix == ".pdf":
            assert result["locators"]["report_ref"][0]["locator"].startswith("page=1;box=")
    assert (correct, total) == (17, 17)


def test_scanned_original_requires_review_when_ocr_is_off(monkeypatch):
    monkeypatch.delenv("TRACE_BITE_OCR", raising=False)
    scanned = DATASET / "professional_examples/hospital_scan.pdf"
    result = extract("hospital", "application/pdf", scanned.read_bytes())
    assert {"field": "document", "code": "unreadable_or_scanned"} in result["flags"]
    assert result["fields"]["patient_ref"] is None


def test_conflicting_document_values_do_not_pick_a_winner():
    result = extract("laboratory", "text/plain", b"Sample ID: SYN-80\nResult: positive\nResult: negative\n")
    assert result["fields"]["outcome"] is None
    assert result["flags"].count({"field": "outcome", "code": "conflicting_values"}) == 1
    assert [item["raw"] for item in result["locators"]["outcome"]] == ["positive", "negative"]
