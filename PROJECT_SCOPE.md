# Project scope

Team 59 is planning an academic Foodborne Outbreak Investigator for reviewing suspected foodborne illness and tracing potential exposures. The modeled audience is a food safety investigation team. The demonstration uses a simulated recipient and fictional organizations and people.

[MASTER_PROJECT_SPEC.md](MASTER_PROJECT_SPEC.md) defines the requirements, release classes and acceptance criteria.

## Current delivery

Phase 0 comprises the master specification, requirements checklist, scope, roadmap, assumptions and limitations, and project status. Application code, infrastructure, datasets and service connections are deferred to later phases.

## Essential release

- Individual intake with seven questions, multiple exposures, complaint tracking and consent-based location assistance.
- Restaurant, supplier and batch records with historical changes and two-way tracing.
- Hospital and laboratory evidence intake, extraction review, acknowledgements and evidence requests.
- Normalized, versioned evidence with reviewable entity matches, duplicates, missing data and contradictions.
- Source-linked scientific references, cluster flagging, exposure reconstruction, competing hypothesis ranking and recommended investigation steps.
- Evidence-linked, reviewer-approved reports with PDF and JSON exports, plus reassessment and versioned reports as feedback arrives.
- Scoped access, privacy protections and cautious, auditable language across the workflow.

## Advanced release

Extend the essential release with statistical cohort and case-control analysis, probabilistic ranking and sensitivity analysis, quantified recommendation priority and OCR for scanned reports. Link each enhancement to the master specification and verify against known-answer or synthetic fixtures.

## Simulated integrations

The prototype includes a mock authorized hospital API and a sandbox agency inbox with review-gated delivery receipts and simulated inspection or sampling feedback. These are part of the complete demonstration and have separate acceptance criteria.

## Boundaries

Exclude live government, hospital and laboratory connectivity, actual report dispatch, clinical diagnosis, automated regulatory notices or penalties, public attribution of blame, and continuous location collection. Use synthetic demo records. Use external de-identified records only with explicit authorization and the approved privacy conditions in the master specification.

## Release demonstration

Ingest complaints and professional evidence, resolve a duplicate, flag a synthetic cluster, trace a possible common batch and compare alternatives. Review, export and deliver the first report to the simulated inbox. Then link a returned inspection or lab record, refresh the assessment and demonstrate access to both report versions. Also demonstrate a sparse-evidence investigation that ends without a supported source.
