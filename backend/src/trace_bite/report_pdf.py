"""Render the stored disclosure-safe report snapshot into an academic PDF."""

from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle


def report_pdf(report):
    snapshot = report["snapshot"]
    stats = snapshot.get("statistics", {})
    evidence_refs = {row["version_id"]: f"E-{number:03}" for number, row in enumerate(stats.get("evidence_appendix", []), 1)}
    buffer = BytesIO()
    page_width = 180 * mm
    doc = SimpleDocTemplate(buffer, pagesize=(210 * mm, 297 * mm), leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=20 * mm, bottomMargin=18 * mm, title="TraceBite academic investigation report")
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(name="ReportTitle", fontName="Helvetica-Bold", fontSize=24, leading=29,
                              textColor=colors.HexColor("#163849"), spaceAfter=12))
    styles.add(ParagraphStyle(name="Section", fontName="Helvetica-Bold", fontSize=14, leading=18,
                              spaceBefore=12, spaceAfter=7, keepWithNext=True, textColor=colors.HexColor("#17695e")))
    styles.add(ParagraphStyle(name="ReportBody", fontName="Helvetica", fontSize=9, leading=13, spaceAfter=5,
                              wordWrap="CJK"))
    styles.add(ParagraphStyle(name="Cell", parent=styles["ReportBody"], spaceAfter=0, fontSize=8, leading=11))
    styles.add(ParagraphStyle(name="TableHeader", parent=styles["Cell"], fontName="Helvetica-Bold", textColor=colors.white))
    story = []

    def para(value, style="ReportBody"):
        return Paragraph(escape(str(value).replace("·", "-").replace("—", "-").replace("–", "-")), styles[style])

    def heading(value):
        story.append(para(value, "Section"))

    def text(value):
        story.append(para(value))

    def references(versions):
        return ", ".join(evidence_refs.get(value, value) for value in versions) or "None attributed"

    def table(headers, rows, fractions=None):
        if not rows:
            text("Unavailable in the saved analysis.")
            return
        widths = [page_width * part for part in fractions] if fractions else [page_width / len(headers)] * len(headers)
        grid = Table([[para(value, "TableHeader") for value in headers]] +
                     [[para(value if value is not None else "Unknown", "Cell") for value in row] for row in rows],
                     colWidths=widths, repeatRows=1, hAlign="LEFT", splitInRow=1)
        grid.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#163849")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#edf4f2"), colors.white]),
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        story.append(grid)
        story.append(Spacer(1, 5))

    story.append(para("Foodborne Outbreak Investigator", "ReportTitle"))
    text("TEAM 59 | ACADEMIC DECISION SUPPORT | SIMULATED GOVERNMENT OUTPUT")
    text(f"Investigation {report['investigation_id']} | Report version {report['version']} | {report['review']}")
    text(f"Run {snapshot['run_number']} | Model {snapshot['model_version']} | Catalog {snapshot['catalog_version']}")
    text("Synthetic demonstration data." if snapshot.get("synthetic") else "Academic decision support. Restricted investigation material.")
    heading("1. Executive summary")
    text(f"Outcome: {snapshot['outcome'].replace('_', ' ')}. {snapshot['affected_case_groups']} affected case groups, "
         f"{snapshot['candidate_cluster_count']} candidate clusters.")
    text("Candidate investigations require independent assessment. Source associations do not establish responsibility.")
    heading("2. Case and symptom analysis")
    text(f"Observed case groups: {stats.get('observed_people', 'Unknown')}; affected case groups: {snapshot['affected_case_groups']}.")
    table(["Reported symptom", "Affected case groups"], list(stats.get("symptom_frequencies", {}).items()), [.75, .25])
    heading("3. Temporal and geographical findings")
    table(["Onset date (UTC)", "Case groups"], list(stats.get("onset_curve_utc", {}).items()), [.75, .25])
    text(f"Uncertain onset day: {stats.get('uncertain_onset_day_count', 'Unknown')}.")
    table(["Exposure date (UTC)", "Reported events"], list(stats.get("exposure_timeline", {}).items()), [.75, .25])
    table(["Approximate venue cell", "Case groups"], [[f"{row['latitude']:.1f}, {row['longitude']:.1f}", row["case_groups"]]
          for row in stats.get("geography", [])], [.75, .25])
    text(stats.get("geography_note", "No aggregated geographical evidence is available."))
    heading("4. Food, restaurant and supply-chain analysis")
    for name, key in (("Food", "food_exposure_frequencies"), ("Restaurant branch", "restaurant_exposure_frequencies")):
        table([name, "Affected case groups"], list(stats.get(key, {}).items()), [.75, .25])
    table(["Food / restaurant", "Ingredient / supplier", "Batch / dated delivery reference"],
          [[f"{row['food']} / {row['restaurant']}", f"{row['ingredient']} / {row['supplier']}",
            f"{row['batch']} / {row['delivery_revision_id']}"] for row in stats.get("supply_chain", [])], [.34, .34, .32])
    text("Supply-chain paths describe candidate ingredient use. Each recorded delivery can support a possible trace.")
    heading("5. Laboratory findings")
    table(["Evidence reference", "Sample / outcome", "Verification"],
          [[references([row["evidence_version_id"]]), f"{row['sample_type']} / {row['outcome']}", row["verification"]]
           for row in stats.get("laboratory_findings", [])], [.55, .25, .20])
    heading("6. Ranked hypotheses and possible clinical profiles")
    for row in snapshot["hypotheses"]:
        text(f"{row['dimension']} | Rank {row['rank']} | {row['label']} | {row['support_level']} | {row['relative_evidence_points']} ordinal points")
        text(row.get("explanation", "Explanation unavailable."))
        if row.get("registry_target_ids"):
            text("Registry references: " + ", ".join(f"{key} {value}" for key, value in row["registry_target_ids"].items() if value))
        text("Supporting evidence: " + references(row.get("supporting_evidence_ids", [])))
        text("Contradictory evidence: " + references(row.get("contradictory_evidence_ids", [])))
        if row.get("missing_evidence"):
            text("Missing: " + "; ".join(row["missing_evidence"]))
    heading("7. Missing information, uncertainty and statistics")
    text("Ranking unstable in sensitivity checks: " + str(snapshot.get("ranking_unstable", "Unavailable")))
    study = snapshot.get("comparison_study") or {}
    if study:
        text(f"Reviewed study: {study['design']}; counts {study['table']}; odds ratio {study['odds_ratio']}.")
        if study.get("relative_risk"):
            text(f"Relative risk {study['relative_risk']}; attack rates {study['attack_rates']}.")
        text(study["limitation"])
    else:
        text("No suitable reviewed comparison design was saved. Risk estimates are unavailable.")
    table(["Evidence gap", "Reference"], [[item["code"], references(item["evidence_version_ids"])]
          for item in snapshot.get("evidence_gaps", [])], [.42, .58])
    heading("8. Recommended investigation actions")
    for item in snapshot["recommendations"]:
        text(f"{item['priority']}. {item['action']}")
        text(f"{item['reason']} Missing: {item['missing_evidence']} Stakeholder: {item['responsible_stakeholder']}.")
        text(f"Usefulness {item['expected_usefulness']}; feasibility {item['feasibility']}. {item['limitations']}")
    heading("9. Scientific references")
    for source in snapshot["scientific_references"]:
        text(f"{source['title']} - {source['url']}")
    heading("10. Model assumptions and limitations")
    for item in snapshot.get("model_assumptions", []) + snapshot["limitations"]:
        text(item)
    if snapshot.get("rank_changes"):
        heading("Ranking changes from earlier version")
        table(["Hypothesis", "Movement", "Evidence-linked explanation"],
              [[row["hypothesis_id"], row["movement"], row["reason"]] for row in snapshot["rank_changes"]], [.30, .15, .55])
    heading("Evidence appendix")
    text("Evidence versions refer to restricted source records in the investigator workspace. Source originals and personal details are excluded.")
    table(["Ref", "Version ID", "Source", "Verification / revision"],
          [[evidence_refs[row["version_id"]], row["version_id"], row["source_kind"], f"{row['verification']} / {row['version']}"]
           for row in stats.get("evidence_appendix", [])], [.10, .51, .17, .22])
    heading("Dated supply-chain evidence links")
    table(["Delivery revision", "Attributed exposure evidence"],
          [[row["delivery_revision_id"], references(row["evidence_version_ids"])] for row in stats.get("supply_chain", [])], [.40, .60])

    def furniture(canvas, current):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#355867"))
        canvas.drawString(15 * mm, 285 * mm, "TRACEBITE / TEAM 59")
        canvas.drawRightString(195 * mm, 285 * mm, "ACADEMIC PROTOTYPE")
        canvas.line(15 * mm, 282 * mm, 195 * mm, 282 * mm)
        canvas.drawString(15 * mm, 9 * mm, "Simulated investigation output")
        canvas.drawRightString(195 * mm, 9 * mm, f"Page {current.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=furniture, onLaterPages=furniture)
    return buffer.getvalue()
