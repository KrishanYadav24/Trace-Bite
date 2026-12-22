# Investigator dashboard and academic outputs

Prompt 13 extends the investigation workbench with data-driven dashboard views, evidence-linked reports and scoped requests. The existing hypothesis engine remains the source of saved rankings.

## Workspace

- The overview counts distinct pseudonymous people and applies reviewed duplicate merges from authorised evidence. It reports original complaint and professional source counts, assigned candidate/open investigation counts and unresolved evidence requests. Unresolved duplicate identities may still affect the distinct-person count. Verified symptomatic people have a current verified evidence version. Verified evidence alone cannot establish an externally confirmed outbreak.
- The investigation workspace exposes pseudonymous case records, reviewable evidence, attributed symptom frequencies, UTC onset and exposure bars, documented comparison statistics and missing-data reasons.
- Geographic exposure cells derive only from registered restaurant locations, rounded to one decimal degree. Cells containing fewer than three affected case groups are suppressed. Residential and device coordinates are excluded from these visualizations and report exports. Cell counts may overlap for people reporting multiple venues.
- Categorical bars use CSS with visible values and the geographic chart uses a local coordinate grid. These representations avoid extra chart libraries and network-dependent base maps while retaining accessible counts and approximate coordinates in the offline prototype.
- The interactive Cytoscape graph has scoped filter controls for restaurant, supplier, ingredient and exposure dates. Filters select matching exposures and retain their candidate paths. Inspect nodes and edges for evidence or registry revision references. Forward and backward traces use the historical registry links. Dashed candidate edges do not establish consumed lot or source.
- The hypothesis workspace displays separate source and clinical compatibility rankings, side-by-side source comparison, model assumptions, evidence attribution and sensitivity scenarios.
- The report workspace records recommendation dispositions, approved report delivery, additional evidence requests, feedback and reanalysis history. The public complaint receipt workflow remains the individual-facing output.

## Report snapshot and exports

Analysis runs created in Prompt 13 freeze statistics and evidence identifiers alongside the existing hypothesis, comparison-study and provenance results. The report snapshot records the investigation reference, version, model, case counts, temporal and approximate geographical findings, food and restaurant counts, dated ingredient and delivery links, laboratory findings, ranked alternatives, supporting and contradictory version IDs, gaps, recommendations, scientific references and assumptions.

PDF and JSON exports render the same immutable saved snapshot and identify the current review state. Older saved versions remain available with explicit unavailable sections where the original snapshot omitted details. JSON exports are validated against the [report envelope schema](docs/report-export.schema.json). PDF generation uses ReportLab with running headers, footers, repeatable table headings and an evidence appendix.

The exports exclude direct patient identifiers, raw intake text, original files, source storage paths and precise device locations. The source appendix contains restricted evidence version identifiers. In non-synthetic investigations registry labels are pseudonymised. Academic sandbox delivery is restricted to synthetic investigations and synthetic recipient organisations, requires separate platform approval and never triggers government communication.

## New API routes

All routes are relative to /api/v1. Analyst routes require an assigned investigator or reviewer. Mutations require CSRF and role scope.

| Method and route | Request and response |
| --- | --- |
| GET /investigator/overview | Counts within synthetic intake or assigned evidence and recent assigned investigations |
| GET /investigations/{id}/graph | Optional restaurant_id, supplier_id, ingredient_id, start, end; scoped graph nodes, edges and candidate paths |
| POST /investigations/{id}/hypothesis-runs/{run}/recommendations/{action} | State (reviewed, requested, completed, rejected) and reason; updated disposition |
| GET /investigations/{id}/reports/{version}/export/{format} | PDF or structured JSON attachment |
| POST /sandbox/deliveries/{delivery}/acknowledge | Idempotent recorded acknowledgement with timestamp |
| GET /sandbox/deliveries/{delivery}/export/{format} | Delivered snapshot as a PDF or JSON attachment for the addressed simulated account |
| GET /investigations/{id}/professional-requests | Scoped request history and eligible simulated organisations |
| POST /investigations/{id}/professional-requests | Organisation ID and summary; scoped request |
| GET /professional-requests | Addressed hospital or laboratory request list |
| POST /professional-requests/{id}/response | Submission ID belonging to the same organisation; linked response receipt |

Professional requests and responses are scoped by organisation, and linking a response does not bypass evidence intake review or automatically change an investigation. Recommendation changes are recorded with actor, reason, latest state and audit entries. Report receipts record delivery and acknowledgement separately. The simulated authority remains an academic role.

## Sample exports

Generated directly from the first two synthetic investigations using the real reasoning service. These example reports are labelled draft and academic. They are available as [first PDF](output/pdf/synthetic-investigation-1.pdf), [first JSON](output/pdf/synthetic-investigation-1.json), [second PDF](output/pdf/synthetic-investigation-2.pdf) and [second JSON](output/pdf/synthetic-investigation-2.json).

To reproduce, use an isolated database with revision 0011 applied. Set TRACE_BITE_DATABASE_URL as shown in [setup](APPLICATION_SETUP.md), then run:

```powershell
.\.venv\Scripts\python -m database.seeds.seed
.\.venv\Scripts\python -m scripts.export_sample_reports
.\.venv\Scripts\python -m pytest -q
npm.cmd --prefix frontend run build
```

The example exporter rolls back the analysis and report rows after writing the artifacts. Interactive report versions are saved and approved through the application workflow.
