# System architecture

Team 59 · Foodborne Outbreak Investigator · Architecture v1.0

[Master specification](MASTER_PROJECT_SPEC.md) governs the design. [API specification](API_SPECIFICATION.md), [security design](SECURITY_DESIGN.md) and [repository structure](REPOSITORY_STRUCTURE.md) define the companion contracts. This is an academic prototype with a simulated recipient.

## Deployment and stack

Use a modular monolith with explicit application services, plus background workers built from the same Python source. Deploy a same-origin React UI and FastAPI API, PostgreSQL, a general worker and a restricted extraction worker with Docker Compose. Store uploads and exports on private volumes behind a file adapter. Use Alembic for SQLAlchemy migrations and a dedicated migration job. PostgreSQL owns domain records and durable jobs. Scientific index files and graph projections are rebuildable.

| Area | Selected components and rationale |
| --- | --- |
| User interface | React, TypeScript and Vite, with Tailwind CSS and shadcn/ui. Cytoscape.js renders bounded trace subgraphs, Recharts renders statistics, and Leaflet renders coarse exposure summaries with locally packaged map data. Tables provide accessible alternatives to maps and graphs. |
| API and persistence | FastAPI and Pydantic expose versioned contracts. PostgreSQL, SQLAlchemy and Alembic handle relational integrity, migrations and transactions. A PostgreSQL job queue keeps local deployment small. |
| Evidence and reports | PyMuPDF handles text PDF extraction and page provenance. Plain text uses a bounded decoder. ReportLab generates PDF from the approved JSON snapshot. Review PyMuPDF's AGPL and commercial licensing options before choosing distribution terms. [PyMuPDF licensing](https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright) |
| Investigation | Pandas, NumPy and SciPy compute snapshot-bounded summaries and documented statistical estimates. NetworkX handles directed multigraph traversal. Essential ranking uses a versioned ordinal rubric, with a pgmpy Bayesian model gated on validation for the advanced release. |
| Scientific retrieval | Local TF-IDF vectors and cosine similarity via SciPy sparse matrices, with agent and topic filters and exact lookup. A reviewed catalog can be indexed and queried offline. |
| Verification | Pytest for policy, domain, integration and known-answer tests. Playwright for browser workflows and access boundaries. Docker Compose supplies the local integration environment. |

```mermaid
flowchart LR
    P["Complainant"] --> UI["React stakeholder interfaces"]
    O["Restaurant, supplier, hospital and laboratory"] --> UI
    I["Platform investigator and reviewer"] --> UI
    S["Simulated government reviewer"] --> UI
    H["Simulated hospital client"] --> API
    UI --> API["FastAPI and authorization policy"]
    API --> DB[("PostgreSQL")]
    API --> Files[("Private originals and exports")]
    DB --> X["Restricted extraction worker"]
    Files --> X
    X --> DB
    DB --> W["General worker"]
    W --> AI["Graph, cluster, statistics, ranking and recommendations"]
    AI --> KB[("Published scientific index")]
    W --> DB
    W --> Files
    W --> Inbox["Simulated delivery adapter"]
    Inbox --> DB
```

## Module contracts

| Layer | Responsibilities | Inputs | Outputs | Dependencies and requirements |
| --- | --- | --- | --- | --- |
| 1. Stakeholder interfaces | Render complaint and consent flow, business registries, professional intake and request inboxes, investigation workbench and separate simulated inbox. | User input, scoped API views and job states. | Typed commands, receipts, charts, map and graph views, reviewed downloads. | API, React stack and visualization libraries. REG-01–04, SUP-01–02, IN-01–07, REP-01–02, SIM-02. |
| 2. Authentication and authorization | Authenticate staff, complaint receipt holders and the sandbox client. Enforce role, object scope, review capabilities and auditing. | Credential, request context, memberships, assignment and resource state. | Scoped principal or typed denial, audit record. | Identity repositories and policy service. SAFE-01–03, SIM-01–02. |
| 3. Evidence ingestion | Persist original source and receipt, handle replay, link claimed context and queue extraction or validation. | Complaints, structured submissions, quarantined uploads, request references, authenticated actor. | Submission ID, source record, acknowledgement and job. | Authorization, private file adapter, PostgreSQL. IN-01–07, DATA-04, SIM-01. |
| 4. Document extraction | Extract candidate hospital or lab fields and provenance, preserving the original and flagging unreadable fields. Advanced OCR uses a local adapter. | Accepted upload ID, document type, extraction configuration. | Candidate values with page and bounding box or text-line references, parser version, missing and review flags. | Restricted worker, PyMuPDF, bounded text decoder. IN-05–06, DATA-04–05. |
| 5. Validation and entity resolution | Normalize values, detect contradictions and probable duplicates, propose canonical links and apply reviewed decisions. | Structured or extracted fields, registries, aliases and prior evidence. | Evidence revisions, raw and normalized fields, typed flags, review tasks and approved case links. | Evidence repositories, investigator review and vocabulary versions. DATA-01–04. |
| 6. Relational database | Own transactions, historical revisions, source pointers, access scopes, job leases and immutable analysis and report references. | Scoped repository commands, effective times, expected versions. | Persisted rows, current and historical views, job state and audit references. | PostgreSQL, SQLAlchemy, Alembic. REG-01–04, SUP-01–02, DATA-01–04, REP-03, SAFE-01. |
| 7. Scientific knowledge base | Curate authoritative entries and publish immutable catalog and local search index versions. | Reviewer-approved entries, source citations, agent and topic queries. | Ranked source passages and structured compatibility reference records with version. | Separate catalog tables, local vector search and controlled publication. SCI-01, INV-01. |
| 8. Supply-chain graph | Build a dated directed multigraph, match exposure and recipe histories, and trace arcs in both directions. | Snapshot ID, typed seed, direction, event-time interval and traversal bounds. | Nodes, versioned edges, paths, alternatives, gaps and truncation flags. | Registry and evidence snapshots, NetworkX. REG-03, SUP-02, INV-03. |
| 9. Outbreak detection | Evaluate symptom and time-window compatibility and flag candidate clusters with membership rules. | Deduplicated cases, onset and exposure intervals, coarse exposure geography, references and configuration. | Compatibility reasons, candidates, missing counts and member explanations. | Validation, catalog, case snapshots, deterministic analytics. INV-01–02. |
| 10. Statistical analysis | Compute descriptive summaries and, when design and denominator checks pass, support cohort and case-control estimates. | Snapshot, case definition, study design, group membership and analysis configuration. | Counts, distributions, missingness, estimates, intervals, assumptions and suppression reasons. | Pandas, NumPy, SciPy. INV-06, REP-01. |
| 11. Hypothesis generation and ranking | Generate competing explanations, combine distinct evidence groups, show ordinal ranks, ties, conflicts and insufficient evidence. Advanced mode evaluates a validated probabilistic model. | Candidate clusters, traces, compatibility and study results, verified evidence and model settings. | Ranked hypotheses, evidence references, uncertainty, sensitivity where available and rationale. | Graph, detection, statistics and catalog. INV-04, INV-07, SAFE-02. |
| 12. Recommendations | Prioritize information-gathering objectives by how well they distinguish hypotheses and their feasibility. | Ranked alternatives, gaps, available records or samples, effort and turnaround. | Ordered suggested inspections, records requests and sampling or testing objectives for human review. | Ranking and documented feasibility policy. INV-05, INV-08. |
| 13. Report generation | Freeze evidence-linked drafts, collect review decisions, generate redacted PDF and JSON from one approved snapshot and protect downloads. | Analysis run, material claim references, report audience, template and reviewer decision. | Immutable version, artifact metadata and authorized exports. | ReportLab, file adapter, authorization, audit. REP-01–03, SAFE-01–02. |
| 14. Simulated government delivery | Deliver an approved report version to an in-app sandbox inbox and issue a durable receipt. | Platform reviewer, approved version and configured sandbox recipient ID. | Delivery job, inbox item or existing receipt on replay. | Report approval, outbox, database and audit. SIM-02, SAFE-03. |
| 15. Investigation feedback and reanalysis | Connect accepted inspection or lab evidence to an investigation and trigger an idempotent reassessment. | Delivery feedback or investigator-linked evidence, predecessor report and newer evidence snapshot. | Analysis run, evidence and ranking diff, successor draft and job status. | Ingestion, validation, investigation engines and reports. REP-03, SIM-02. |

Application services own use cases, state transitions and transactions. Analysis modules consume typed input snapshots and return results without importing FastAPI, ORM models, network clients or file storage. Only workflow orchestration publishes jobs, reports or external-facing projections.

## Data ownership and reproducibility

| Store | Principal records and constraints |
| --- | --- |
| Identity and scope | Accounts, organizations, memberships, assignment and review grants, sessions, receipts and service credentials. Scope is resolved from verified claims and server-side links. |
| Registry | Branches, practices, inspections, menus, recipes, ingredients, suppliers, products, batches, origins, purchases, deliveries and verification tasks. Batch identity is supplier-scoped. Mutable facts have revision rows and logical IDs. |
| Intake and evidence | Complaint and exposure records, submissions, source objects, evidence versions, field provenance, canonical cases, aliases, flags, entity candidates, merge decisions and evidence requests. Duplicate decisions preserve both submission histories. |
| Investigation | Case membership, snapshot manifest, graph projection metadata, runs, hypothesis evaluations, recommendations and external determination records. |
| Outputs and operations | Report versions, review decisions, artifact references, inbox deliveries, feedback links, audit events, job leases, idempotency records and transactional outbox entries. |
| Scientific catalog | Source, citation, version, review disposition, structured reference and vector index manifest. Index input is reviewed scientific material only. |

Use opaque IDs and foreign keys. Versioned facts record effective time and recorded time. A trace applies effective-time overlap to the food exposure interval using fact revisions captured by the selected snapshot. Later-entered corrections are visible to new snapshots. Prior manifests pin explicit revision IDs and remain reproducible. An unknown interval is represented explicitly and remains a trace gap when the data cannot support a dated linkage. Preserve timezone and precision alongside normalized temporal bounds.

Freeze a manifest before an analysis run. It contains evidence and registry revisions, canonical case membership, catalog and algorithm versions, configuration, time bounds and a seed when applicable. Store job/run/trace limits and results with the manifest. Index lookups by organization, investigation, effective date and linked evidence. Add uniqueness constraints for revisions, case associations, feedback acceptance and report-version delivery.

Source bytes are staged privately and durably finalized before a transaction inserts their reference. If the transaction fails, a reconciler removes unreferenced staged bytes after a grace period. A committed submission and its first job are written together. Workers claim short leases, retry transient failures with bounded backoff, reclaim expired leases and commit one result per job identity with lease fencing. Hold failed jobs for authorized review. Use PostgreSQL row locks with `SKIP LOCKED` for queue claims only. [PostgreSQL locking clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE)

## Data flow

```mermaid
flowchart TD
    Inputs["Complaint, registry update, professional evidence or feedback"] --> Intake["Authorize, acknowledge and preserve source"]
    Intake --> Raw[("Restricted source and consent records")]
    Raw --> Extract["Extract candidate fields when applicable"]
    Intake --> Structured["Read structured fields"]
    Extract --> Validate["Normalize, validate and resolve entities"]
    Structured --> Validate
    Validate --> Review["Review conflicts, possible duplicates and proposed links"]
    Review --> Evidence[("Versioned evidence and history")]
    Evidence --> Snapshot["Freeze investigation snapshot"]
    Catalog[("Separate reviewed scientific catalog")] --> Snapshot
    Snapshot --> Engines["Trace, detect, analyze, rank and recommend"]
    Engines --> Draft["Evidence-linked report draft"]
    Draft --> Approval["Platform review and redaction"]
    Approval --> Exports["Versioned PDF and JSON"]
    Exports --> Inbox["Simulated inbox"]
    Inbox --> Inputs
```

## Complaint submission

```mermaid
sequenceDiagram
    actor Reporter
    participant UI as Complaint UI
    participant API as Intake API
    participant DB as PostgreSQL
    participant Worker as Validation worker
    Reporter->>UI: Answer seven questions and add exposures
    opt Reporter requests approximate location assistance
        UI->>Reporter: Request once and offer manual entry
    end
    UI->>API: Submit with scoped intake session and retry key
    API->>DB: Commit complaint, receipt, source and validation job
    API-->>UI: 201 confirmation and one-time display of receipt secret
    Worker->>DB: Normalize exposures and flag possible duplicates
    Reporter->>UI: Redeem receipt when returning
    UI->>API: Exchange receipt for complaint-scoped session
    API-->>UI: Scoped status and follow-up
```

## Hospital report ingestion

```mermaid
sequenceDiagram
    actor Hospital as Hospital representative
    participant API as Intake API
    participant Store as Private quarantine
    participant DB as PostgreSQL
    participant Worker as Extraction worker
    participant Review as Investigator
    Hospital->>API: Upload document or submit structured fields
    alt Document
        API->>Store: Validate envelope and finalize private source
        API->>DB: Commit submission, source reference and extraction job
        API-->>Hospital: 202 receipt and job link
        Worker->>Store: Read scoped file
        Worker->>DB: Save candidates and page provenance
    else Structured
        API->>DB: Commit submission, original payload and validation job
        API-->>Hospital: 202 receipt and job link
    end
    DB-->>Review: Surface normalized evidence and review flags
    Review->>API: Resolve flagged fields or accept scoped evidence
    API->>DB: Append review decision and evidence revision
```

## Supply-chain tracing

```mermaid
flowchart TD
    Seed["Choose exposure, branch, delivery or batch and snapshot"] --> Time["Select records valid during relevant event intervals"]
    Time --> Graph["Build directed NetworkX multigraph with versioned evidence edges"]
    Graph --> Direction{"Trace direction"}
    Direction -->|Backward| Back["Walk from exposure through meal, ingredient and delivery to batch and origin"]
    Direction -->|Forward| Forward["Walk from batch through deliveries to recipients and plausible exposures"]
    Back --> Output["Return bounded paths, alternatives, provenance and missing links"]
    Forward --> Output
```

Store directed relationships in supply direction, from origin toward exposure, with stable edges tied to evidence. Time and inventory gaps can yield candidate paths. Label them separately from documented paths. Bound depth, nodes and edges, detect cycles and disclose truncation. Preserve alternatives when a branch or batch match is ambiguous.

## AI investigation

```mermaid
flowchart TD
    Snap["Load frozen evidence and catalog versions"] --> Signals["Deduplicate, check compatibility and identify candidate clusters"]
    Signals --> Analysis["Build trace paths and compute scoped statistics"]
    Analysis --> Candidates["Generate competing explanations and group dependent evidence"]
    Candidates --> Rank["Apply versioned ordinal rubric or validated advanced model"]
    Rank --> Gate{"Adequate discriminating evidence?"}
    Gate -->|Yes| Compare["Present ranking, ties, contrary evidence and uncertainty"]
    Gate -->|No| Gaps["Record insufficient evidence and unresolved alternatives"]
    Compare --> Actions["Prioritize feasible actions for human review"]
    Gaps --> Actions
    Actions --> Draft["Save run and draft with citations"]
```

Run compatibility checks against onset and exposure intervals and retain indeterminate results. Cluster deduplicated cases using versioned temporal windows and exposure geography, with explicit membership and missing-location counts. Keep descriptive counts separate from advanced case-control or cohort estimates. Require known denominators, explicit missingness and a named interval method for applicable estimates. Report suppressed estimates when study assumptions fail.

The essential rubric compares independently sourced epidemiologic, trace and reviewed laboratory evidence groups. Keep support, contradiction and missing data separate. Use a versioned ordered rubric with explicit tie and abstention rules and record each conclusion's source. Data copied between sources stays in the same evidence group. Include credible alternative explanations and allow a source-unknown outcome. The optional pgmpy model uses documented priors and conditional distributions, represents dependency between related observations, marginalizes unknown observations and records sensitivity to assumptions. Publish a probability only after model interpretation and validation are documented. Advanced action ranking can compare expected reduction in hypothesis uncertainty under candidate action outcomes, subject to feasible costs and availability. Fall back to the ordinal action rationale when inputs are incomplete.

Curated reference retrieval, parsing, graph traversal, statistical analysis, rubric evaluation and template-based report generation run locally without a paid external LLM API. Editable narrative drafts may summarize evidence only through referenced findings. Approval stays with authorized platform reviewers.

## Government report submission

```mermaid
flowchart TD
    Draft["Draft pinned to analysis and evidence versions"] --> Review{"Assigned platform reviewer decision"}
    Review -->|Return| Edit["Create successor draft with review notes"]
    Edit --> Review
    Review -->|Approve| Freeze["Freeze report version and render redacted PDF and JSON"]
    Freeze --> Deliver["Reviewer queues delivery to configured sandbox"]
    Deliver --> Inbox["Simulated Government Reviewer receives approved version"]
    Inbox --> Receipt["Persist timestamped receipt and audit event"]
```

## New laboratory evidence and reassessment

```mermaid
flowchart TD
    Lab["Lab representative submits a new or amended result"] --> Intake["Ingest, validate and retain original and provenance"]
    Sim["Simulated reviewer submits inspection or sampling feedback"] --> Intake
    Intake --> Accept["Assigned investigator accepts and links evidence"]
    Accept --> Snap["Freeze newer snapshot and queue one reassessment"]
    Snap --> Run["Rerun analysis and compare with released predecessor"]
    Run --> Next["Create successor draft with evidence and ranking diff"]
    Next --> Gate["Platform review and optional simulated redelivery"]
    Run --> History["Earlier approved snapshot and exports remain addressable"]
```

Status is tracked independently for submissions, jobs, investigations, reports and deliveries. Accepting newly linked evidence advances the investigation evidence revision. A worker compares its input revision to the investigation revision before marking results current. A completed older run remains in history and newer pending evidence gets its own run. Reports follow their own review lifecycle and version numbers.
