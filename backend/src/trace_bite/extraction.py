"""Bounded, deterministic professional document extraction for synthetic reports."""

import csv
import io
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timezone
from uuid import UUID

HOSPITAL_FIELDS = {
    "report_ref": ("hospital reference id", "hospital ref", "report id"),
    "patient_ref": ("patient reference", "pseudonymous patient reference", "patient id"),
    "symptoms": ("reported symptoms", "presenting symptoms"),
    "onset": ("symptom onset", "onset date"),
    "consultation_date": ("admission date", "consultation", "admission"),
    "suspected_diagnosis": ("clinical impression", "provisional diagnosis"),
    "clinical_test_results": ("test results", "clinical tests"),
    "food_exposures": ("exposure history", "reported food exposure history", "foods"),
    "report_date": ("reported at", "issued date", "report timestamp"),
}
LAB_FIELDS = {
    "report_ref": ("laboratory reference", "lab ref", "report id"),
    "sample_id": ("sample reference", "specimen id"),
    "sample_type": ("specimen type", "sample matrix"),
    "collection_date": ("collected at", "collection timestamp"),
    "collection_location": ("sample origin", "collection site"),
    "branch_id": ("restaurant branch id",),
    "ingredient_id": ("associated ingredient id",),
    "batch_id": ("batch reference", "associated batch id"),
    "investigation_id": ("investigation reference",),
    "methodology": ("testing method", "method", "test methodology"),
    "organism": ("organism detected", "reported organism"),
    "strain": ("strain information", "strain id"),
    "outcome": ("result", "test outcome"),
    "limitations": ("relevant limitations", "test limitations"),
    "report_date": ("reported at", "issued date", "report timestamp"),
}
COMMON_UNKNOWN = {"", "unknown", "n/a", "not available", "not reported", "unspecified"}
MINIMUM = {"hospital": ("report_ref", "patient_ref", "symptoms", "onset"),
           "laboratory": ("report_ref", "sample_id", "sample_type", "outcome")}
OUTCOMES = {"positive", "negative", "inconclusive", "pending"}
FORMATS = {"application/pdf": "pdf", "application/json": "json", "text/csv": "csv", "text/plain": "text"}


def key(text):
    return re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")


def timestamp(value):
    if isinstance(value, dict):
        value = value.get("start")
    if not isinstance(value, str):
        return None
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), datetime.min.time(), timezone.utc)
        instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return instant if instant.tzinfo else None
    except ValueError:
        return None


def normalize(name, value):
    if value is None or isinstance(value, str) and value.casefold().strip() in COMMON_UNKNOWN:
        return None, "unknown"
    if name in {"report_date", "consultation_date", "collection_date", "onset"}:
        return (value, None) if timestamp(value) else (None, "invalid_date")
    if name in {"branch_id", "ingredient_id", "batch_id", "investigation_id"}:
        try:
            return str(UUID(str(value))), None
        except ValueError:
            return None, "unresolved_reference"
    if name in {"symptoms", "food_exposures", "clinical_test_results"}:
        if isinstance(value, str):
            source = value.strip()
            if source.startswith("["):
                try:
                    value = json.loads(source)
                except (ValueError, RecursionError):
                    return None, "invalid_list"
            else:
                value = [part.strip() for part in re.split(r"[;,]", value) if part.strip()]
        if not isinstance(value, list) or len(value) > 40 or not all(isinstance(item, (str, dict)) for item in value):
            return None, "invalid_list"
        if name == "symptoms":
            if not all(isinstance(item, str) and 1 <= len(item) <= 100 for item in value):
                return None, "invalid_symptom"
            return list(dict.fromkeys(item.strip().casefold() for item in value if item.strip())), None
        if len(json.dumps(value)) > 12000:
            return None, "field_too_large"
        return value, None
    if not isinstance(value, str) or len(value) > 4000:
        return None, "invalid_value"
    value = value.strip()
    if name == "sample_type":
        normalized = key(value)
        return (normalized, None) if normalized in {"food", "clinical", "water", "environmental"} else (None, "unrecognized_sample_type")
    if name == "outcome":
        normalized = key(value)
        normalized = {"detected": "positive", "not_detected": "negative", "indeterminate": "inconclusive"}.get(normalized, normalized)
        return (normalized, None) if normalized in OUTCOMES else (None, "unrecognized_result")
    if name in {"report_ref", "patient_ref", "sample_id"} and len(value) > 160:
        return None, "field_too_large"
    return value, None


def candidates(kind, observed):
    definitions = HOSPITAL_FIELDS if kind == "hospital" else LAB_FIELDS
    aliases = {key(alias): name for name, options in definitions.items() for alias in (name, *options)}
    fields = {}
    locators = {}
    records = set()
    flags = []
    for name, raw, locator in observed:
        field = aliases.get(key(name))
        if field is None:
            continue
        value, issue = normalize(field, raw)
        locators.setdefault(field, []).append({**locator, "raw": raw})
        if field in records and fields[field] != value:
            fields[field] = None
            flags.append({"field": field, "code": "conflicting_values"})
        elif field not in records:
            fields[field] = value
        records.add(field)
        if issue:
            flags.append({"field": field, "code": issue})
    for name in definitions:
        if name not in fields:
            fields[name] = None
            if name in MINIMUM[kind] or name == "report_date":
                flags.append({"field": name, "code": "missing"})
    return {"fields": fields, "locators": locators, "flags": flags}


def structured(kind, fields):
    if not isinstance(fields, dict) or len(fields) > 80:
        raise ValueError("Use one structured report object.")
    envelope = fields.get("fields", fields)
    if not isinstance(envelope, dict):
        raise ValueError("The fields member must be an object.")
    prefix = "/fields" if envelope is not fields else ""
    observed = [
        (name, value, {"kind": "json_pointer", "locator": prefix + "/" + name.replace("~", "~0").replace("/", "~1")})
        for name, value in envelope.items()
    ]
    return candidates(kind, observed)


def delimited(kind, content):
    reader = csv.DictReader(io.StringIO(content))
    rows = list(reader)
    if len(rows) != 1 or not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or None in rows[0]:
        raise ValueError("Use a CSV with unique headings and one report row.")
    return candidates(kind, [(name, value, {"kind": "text_lines", "locator": f"2:{name}"}) for name, value in rows[0].items()])


def key_value_lines(lines):
    observed = []
    for text, locator in lines:
        match = re.match(r"^\s*([^:=]{1,100})\s*[:=]\s*(.*?)\s*$", text)
        if match:
            observed.append((match[1], match[2], locator))
    return observed


def pdf_lines(content):
    import pymupdf

    lines = []
    with pymupdf.open(stream=content, filetype="pdf") as document:
        if document.needs_pass or document.page_count > 30:
            raise ValueError("Use an unlocked PDF of at most 30 pages.")
        used_ocr = False
        for number, page in enumerate(document, start=1):
            text = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
            if not text["blocks"] and os.getenv("TRACE_BITE_OCR") == "1":
                try:
                    page_text = page.get_textpage_ocr(language="eng", dpi=150, full=True)
                    text = page.get_text("dict", textpage=page_text)
                    used_ocr = True
                except (RuntimeError, ValueError):
                    pass
            for block in text["blocks"]:
                for line in block.get("lines", []):
                    heading = " ".join(span["text"] for span in line.get("spans", []))
                    heading = heading.strip()
                    if heading:
                        box = ",".join(str(round(value, 2)) for value in line["bbox"])
                        lines.append((heading[:4500], {"kind": "pdf_region", "locator": f"page={number};box={box}", "excerpt": heading[:320]}))
                    if len(lines) > 3000:
                        raise ValueError("The PDF has too much extracted text.")
    return lines, used_ocr


def extract(kind, media_type, content):
    format_name = FORMATS[media_type]
    if format_name == "pdf":
        lines, used_ocr = pdf_lines(content)
        result = candidates(kind, key_value_lines(lines))
        if not lines:
            result["flags"].append({"field": "document", "code": "unreadable_or_scanned"})
        if used_ocr:
            result["flags"].append({"field": "document", "code": "ocr_review_required"})
        return result
    text = content.decode("utf-8-sig")
    if format_name == "json":
        return structured(kind, json.loads(text))
    if format_name == "csv":
        return delimited(kind, text)
    return candidates(kind, key_value_lines(
        [(line, {"kind": "text_lines", "locator": str(number), "excerpt": line[:320]})
         for number, line in enumerate(text.splitlines()[:3000], start=1)]
    ))


def isolated_extract(kind, media_type, content):
    allowed_env = {name: os.environ[name] for name in ("SYSTEMROOT", "WINDIR", "TESSDATA_PREFIX", "TRACE_BITE_OCR")
                   if name in os.environ}
    try:
        child = subprocess.run(
            [sys.executable, "-I", "-m", "trace_bite.extraction", kind, media_type], input=content,
            capture_output=True, check=True, timeout=12, env=allowed_env,
        )
        return json.loads(child.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        result = candidates(kind, [])
        result["flags"].append({"field": "document", "code": "manual_extraction_required"})
        return result


if __name__ == "__main__":
    report_kind, mime = sys.argv[1:]
    print(json.dumps(extract(report_kind, mime, sys.stdin.buffer.read(5 * 1024 * 1024 + 1)), ensure_ascii=True))
