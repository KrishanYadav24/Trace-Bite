# Requirements checklist

[MASTER_PROJECT_SPEC.md](MASTER_PROJECT_SPEC.md) owns requirement definitions and acceptance criteria. Check an item only after its acceptance criteria pass and the evidence is recorded. Canceled or superseded requirements retain their ID and an approved change reference.

## Essential

- [ ] **REG-01** Restaurant and branch identities and locations.
- [ ] **REG-02** Practices, inspections, hygiene records and verification.
- [ ] **REG-03** Versioned menus, recipes, supplier links, purchases and deliveries.
- [ ] **REG-04** Periodic verification and updates on changes.
- [ ] **SUP-01** Supplier, ingredient, product, batch and origin registration.
- [ ] **SUP-02** Delivery history and bidirectional tracing.
- [ ] **IN-01** Seven-question complaint and multiple exposures.
- [ ] **IN-02** Approximate times, unknown answers and informal establishments.
- [ ] **IN-03** Consent-based approximate location and manual entry.
- [ ] **IN-04** Complaint ID, status, follow-up and verified advisories.
- [ ] **IN-05** Hospital uploads and structured evidence with extraction provenance.
- [ ] **IN-06** Laboratory intake across sample types and result states.
- [ ] **IN-07** Hospital and laboratory acknowledgements and scoped requests.
- [ ] **DATA-01** Normalization, raw value retention and retrieval.
- [ ] **DATA-02** Entity matching and reviewable duplicate case detection.
- [ ] **DATA-03** Validation, missing information and contradiction handling.
- [ ] **DATA-04** Evidence provenance and historical versions.
- [ ] **SCI-01** Independently versioned, authoritative scientific reference catalog.
- [ ] **INV-01** Symptom and incubation compatibility.
- [ ] **INV-02** Temporal and geographical candidate outbreak detection.
- [ ] **INV-03** Exposure reconstruction and historical supply-chain graph.
- [ ] **INV-04** Competing hypothesis ranking and insufficient-evidence outcome.
- [ ] **INV-05** Investigation recommendations by information value and feasibility.
- [ ] **REP-01** Evidence-linked investigation report.
- [ ] **REP-02** PDF and versioned JSON exports.
- [ ] **REP-03** Evidence feedback, reassessment and report versioning.
- [ ] **SAFE-01** De-identification, access controls and auditability.
- [ ] **SAFE-02** Scientific claim boundaries and finding labels.
- [ ] **SAFE-03** Stakeholder and regulatory boundaries.

## Advanced

- [ ] **INV-06** Cohort and case-control statistics.
- [ ] **INV-07** Probabilistic ranking and sensitivity analysis.
- [ ] **INV-08** Quantified investigation recommendation priority.
- [ ] **DATA-05** OCR with human verification.

## Simulated integrations

- [ ] **SIM-01** Authorized hospital API intake in a sandbox.
- [ ] **SIM-02** Simulated agency delivery and investigation feedback.

## Phase verification log

When a phase closes, update this checklist and [PROJECT_STATUS.md](PROJECT_STATUS.md) in the same change. Record the date, IDs reviewed, version or commit reference, verification artifacts and any unresolved criteria.

| Phase | IDs and evidence | Result |
| --- | --- | --- |
| 0 | Requirements baseline and six planning documents. | Documentation delivered. All 35 application requirements await verification. |
| Architecture · 2026-12-21 | All 35 IDs reviewed for design coverage in [architecture v1.0](SYSTEM_ARCHITECTURE.md), the [API contract](API_SPECIFICATION.md), [security design](SECURITY_DESIGN.md) and [repository plan](REPOSITORY_STRUCTURE.md). | Validated ID coverage, Markdown links and tables, and all nine Mermaid diagrams with the Mermaid parser. Application acceptance criteria remain unverified and checklist items remain open. |
| Phase 1 database · 2026-12-21 | Alembic `0002` and fixture `synthetic-v1` provide persistence for REG-01–04, SUP-01–02, IN-01–06, DATA-01–04, SCI-01, INV-03–04, REP-01–03, SAFE-01 and SIM-02. See [database design](DATABASE_DESIGN.md), [fixture specification](SYNTHETIC_DATASET_SPEC.md) and [integrity tests](tests/integration/test_database_integrity.py). | PostgreSQL migration, seed, history, trace, provenance, and delivery integrity checks passed. Application acceptance criteria remain open pending workflow and authorization verification. |
| Prompt 4 | [Application setup](APPLICATION_SETUP.md) and [staff/API integration test](tests/integration/test_application.py) address foundation pieces of SAFE-01 and IN-05–06. | Staff sessions, organisation scoping and private upload staging implemented. Evidence extraction and stakeholder acceptance remain open. |
| Prompt 5 | [Registry workflows](REGISTRY_WORKFLOWS.md) cover REG-01–04 and SUP-01–02, with dated batch-to-menu trace and org scope checks. | Registry and tracing are implemented. Full stakeholder acceptance criteria remain open pending workflow verification. |
| Prompt 6 | [Complaint workflow](COMPLAINT_WORKFLOW.md) and [PostgreSQL intake tests](tests/integration/test_complaint_intake.py) cover IN-01–04, DATA-02 and SAFE-01. | Tested denied consent storage, unknown and multiple exposures, duplicate candidates, retry safety and scoped receipts. The five-person questionnaire timing study remains pending. |
| Prompt 7 | [Professional ingestion](PROFESSIONAL_INGESTION.md) covers IN-05–06, DATA-03–05 and SIM-01. | Labelled extraction verified 17 of 17 selected fields. Tested manual review for raster PDFs, source preservation, document and sandbox replays, organisation scoping and reviewer acceptance. Configured OCR quality and full workflow acceptance remain open. |
| Prompt 8 | [Scientific catalog](KNOWLEDGE_BASE_SPEC.md), [source review](SOURCE_REGISTRY.md) and [retrieval tests](tests/unit/test_knowledge.py) cover SCI-01 and reference inputs for INV-01. | Validated release consistency, source-linked structured profiles, offline vector and keyword retrieval, and interval comparisons. Investigation-level citation and reasoning acceptance remain open. |
| Prompt 9 | [Evidence integration and review](INVESTIGATION_WORKBENCH.md) implements DATA-01–04 and supports SAFE-01. | Added labelled matching examples and PostgreSQL verification for scoped source history, retained contradictions and duplicate count changes. |
| Prompt 10 | [Candidate investigation and tracing](INVESTIGATION_WORKBENCH.md) implements INV-01–03 and INV-06 capabilities. | Added tests for common suppliers, different batches, single-branch review, weak time-and-location signals, missing records and study design guards. |
| Prompt 11 | [Explainable AI reasoning](AI_REASONING_MODEL.md) implements INV-04 and the inference and sensitivity foundations of INV-07. | Tested ordinal evidence groups, conflicting specimen results, experimental probability updates and saved runs across the synthetic scenarios. Operational probabilities require separate calibration. |
| Prompt 12 | [Investigation feedback](INVESTIGATION_FEEDBACK.md) and [PostgreSQL workflow tests](tests/integration/test_investigation_workbench.py) address INV-08, REP-01–03 and SIM-02. | Verified qualitative prioritization, explicit probability utility, independent review, simulated delivery, request and feedback replay, evidence-linked ranking changes and immutable report versions. Operational numerical action probabilities and broader application acceptance remain open. |
| Prompt 13 | [Investigator outputs](INVESTIGATOR_OUTPUTS.md), [report schema](docs/report-export.schema.json) and [workflow tests](tests/integration/test_investigation_workbench.py) extend REP-01–03, IN-07, INV-03–05, SIM-02 and SAFE-01–03. | End-to-end testing checks scoped metrics, graph filters, PDF/JSON agreement, source preservation, approval and simulated delivery, acknowledgement, professional request isolation and feedback. Full baseline acceptance audit remains pending. |
