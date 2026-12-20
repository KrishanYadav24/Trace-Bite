# Repository structure

Team 59 · Foodborne Outbreak Investigator · Architecture v1.0

This layout describes future source and runtime files. The architecture phase adds four root-level Markdown documents. Keep the master specification and project tracking documents at the root so they remain easy to find.

```text
Trace-Bite/
  MASTER_PROJECT_SPEC.md
  REQUIREMENTS_CHECKLIST.md
  PROJECT_SCOPE.md
  PROJECT_STATUS.md
  DEVELOPMENT_ROADMAP.md
  ASSUMPTIONS_AND_LIMITATIONS.md
  SYSTEM_ARCHITECTURE.md
  API_SPECIFICATION.md
  SECURITY_DESIGN.md
  REPOSITORY_STRUCTURE.md
  frontend/
    package.json
    src/
      app/                        # Shell, routing and stakeholder layouts
      api/                        # Generated types, client and session integration
      components/ui/              # shadcn/ui components
      features/
        complaints/
        registries/
        professional_intake/
        investigations/
        reports/
        sandbox_inbox/
      visualizations/             # Cytoscape.js, Recharts and Leaflet adapters
  backend/
    pyproject.toml
    src/trace_bite/
      api/v1/                     # FastAPI routes, schemas and error mapping
      application/
        registries/
        evidence/
        investigations/
        reports/
        sandbox/
      auth/                       # Session and resource policy
      domain/                     # Domain identities, rules and workflow states
      persistence/                # SQLAlchemy mappings, repositories and unit of work
      integrations/
        extraction/               # PyMuPDF adapter and optional OCR adapter
        files/                    # Private storage adapter
        report_rendering/         # ReportLab and JSON renderers
      workers/                    # Durable leases, extraction and run orchestration
  ai_engine/
    pyproject.toml
    src/trace_bite_ai/
      contracts/                  # Typed snapshots and results
      knowledge/                  # Offline indexing and query code
      tracing/
      detection/
      statistics/
      hypotheses/
      recommendations/
  database/
    alembic.ini
    migrations/
      versions/
    seeds/                        # Fictional account and catalog reference data
  scientific_knowledge/
    sources/                      # Curated reference material and citations
    manifests/                    # Reviewed releases and index metadata
  synthetic_datasets/
    scenarios/                    # Fictional inputs across stakeholders
    expected_results/             # Versioned known answers with baseline IDs
  tests/
    unit/
    integration/
    contracts/
    fixtures/
    e2e/                          # Playwright configuration and browser flows
  docs/
    decisions/                    # Approved architecture decisions
    contracts/                    # Published OpenAPI and report schema exports
    operations/                   # Local run, backup and restore
  infra/
    docker/                       # Service images and same-origin proxy config
  compose.yaml
  .env.example                    # Variable names and safe local placeholders
  .gitignore
```

## Ownership and dependency boundaries

| Area | Owns | Dependency rule |
| --- | --- | --- |
| Frontend | Roles and workspace UX, client calls and visualizations. | Uses generated API types. Domain computation and permissions stay server-side. |
| Backend | HTTP, identity, application workflows, jobs and adapters. | API and workers call application services, which call domain rules, ports and AI contracts. ORM and external format adapters remain behind ports. |
| AI engine | Reproducible analysis and scientific search. | Consumes versioned typed DTOs with dependencies on numerical, graph and optional Bayesian libraries. Keep API, database and infrastructure imports out. |
| Database | Schema revision and safe seeds. | Alembic targets the backend SQLAlchemy metadata. Apply and test revisions before working processes start against the new schema. |
| Scientific knowledge | Curated releases with source, reviewed timestamp and applicable version. | Include license-compatible sources or reference manifests. Build the local index from a published manifest and store rebuilt index data in private runtime storage. |
| Synthetic datasets and tests | Fictional scenarios, known answers, policy assertions and browser acceptance runs. | Keep expected results synchronized with versioned algorithm settings and master requirement IDs. |
| Documentation and infrastructure | Root governance docs, generated contracts, deployment composition and runbooks. | Store setup secrets, original uploads, artifacts, logs and database backups outside Git. Generate and pin frontend and Python dependency locks during setup. |

## Local deployment boundaries

- The web service serves the Vite build, local map assets and same-origin API forwarding. Only the web edge is exposed to the host by default.
- The API, workers and migration job use the same backend distributions. The default Compose profile uses private networks and volumes for PostgreSQL, scientific indexes, quarantined originals and approved artifacts. The parser has a narrower mount and network policy than the general worker.
- A synthetic seed profile populates the fictional organizations, stakeholders and fixtures. Migration and seed runs have explicit completion gates. Long-running services have readiness probes and shut down with leases eligible for safe reclaim.
- Add Pytest, OpenAPI and report-schema checks, Playwright workflow tests, migration verification and an offline analysis fixture to CI when those entry points exist. Test an empty database migration and an upgrade from the previous supported schema.
