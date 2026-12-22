"""Regenerate the fictional text and scanned professional PDF examples."""

from pathlib import Path

import pymupdf


def generate(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as document:
        page = document.new_page()
        lines = (
            "SYNTHETIC ACADEMIC REPORT",
            "HOSPITAL REFERENCE ID   :   SYN-PDF-301",
            "Patient reference= FICTIONAL-P-301",
            "Reported symptoms : vomiting ; nausea",
            "Symptom onset: unknown",
            "Clinical impression: nonspecific GI illness",
            "Report date: 2025-06-06",
        )
        for number, line in enumerate(lines, start=1):
            page.insert_text((55, 28 + number * 22), line, fontsize=11)
        document.save(destination / "hospital_note.pdf", no_new_id=True)
        raster = page.get_pixmap(dpi=120, colorspace=pymupdf.csGRAY)
        with pymupdf.open() as scanned:
            scanned.new_page(width=page.rect.width, height=page.rect.height).insert_image(page.rect, pixmap=raster)
            scanned.save(destination / "hospital_scan.pdf", deflate=True, no_new_id=True)


if __name__ == "__main__":
    generate(Path("synthetic_datasets/professional_examples"))
