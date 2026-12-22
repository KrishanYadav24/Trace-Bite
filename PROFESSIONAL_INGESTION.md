# Hospital and laboratory ingestion

Sign in as an authorised synthetic hospital or laboratory representative. Submit PDF, a one-report CSV, or one JSON report at a time. The submission acknowledgement links to extraction history and the private original, where applicable. The JSON editor accepts the same structured fields as the simulated API. Contributor accounts see only their organisation's records.

The parser extracts known fields by explicit aliases and validates conservative date, specimen and result forms. A date-only value retains its precision. Unexpected fields are ignored and missing or conflicting values stay visible. PDF provenance includes page and bounding-box coordinates. CSV provenance includes the row and heading. Structured JSON uses field pointers. Human corrections append a new extraction revision.

The academic investigation reviewer opens **Professional evidence review** to inspect, return or accept a submission. Acceptance records the original source, field provenance, reviewer and normalised hospital or laboratory evidence. A review acknowledgement is required for uncertain and missing fields. If a laboratory sample identifier remains unknown, preserve the report without inventing a specimen. A reported result is an attributed observation.

Files are size-limited, stored under opaque private keys and returned as attachments only after a scope check. PDF processing runs in a bounded subprocess with page and time limits. Optional OCR uses local English Tesseract data with `TRACE_BITE_OCR=1` and `TESSDATA_PREFIX` configured. Image-only PDFs without OCR remain marked for manual extraction. Use an isolated worker and reviewed data-handling controls before using external evidence. Review the distribution obligations for the [PyMuPDF licence](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright).

## Simulated authorised API

Set `TRACE_BITE_MOCK_HOSPITAL_ORG=SYN-HOSPITAL-01` and `TRACE_BITE_MOCK_HOSPITAL_TOKEN` to a locally generated token of at least 32 characters before starting FastAPI. Send JSON to `POST /api/v1/sandbox/hospital-submissions` with an `Authorization: Bearer ...` header. Example request body:

```json
{
  "metadata": {"external_submission_id": "SYN-REMOTE-501"},
  "fields": {
    "report_ref": "SYN-HOSPITAL-501",
    "patient_ref": "FICTIONAL-P-501",
    "symptoms": ["nausea"],
    "report_date": "2025-06-07"
  }
}
```

The client reaches the local simulation only. A repeated body returns its existing acknowledgement. An altered submission under the same reference requires correction through the original workflow.

## Fixture verification

[Synthetic report files](synthetic_datasets/professional_examples) include JSON, CSV, a text PDF and a raster PDF. Run `python -m database.seeds.professional_examples` to regenerate the PDFs. The labelled parser checks compare 17 selected fields from three documents, including an explicit unknown. The scan fixture checks the manual-review fallback. These fixtures are narrow tests of supported formats.
