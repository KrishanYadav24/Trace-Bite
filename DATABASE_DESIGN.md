# PostgreSQL database design

Team 59 · Foodborne Outbreak Investigator · Database foundation

The schema implements the persistence layer of the [master specification](MASTER_PROJECT_SPEC.md) and [system architecture](SYSTEM_ARCHITECTURE.md). It separates source observations, investigator decisions and released outputs. The [synthetic dataset specification](SYNTHETIC_DATASET_SPEC.md) documents the fixture and its evaluation boundary.

## Setup and verification

Run these PowerShell commands from the repository root. Use a disposable database for migration and integrity tests. The Compose database listens only on loopback by default. An existing PostgreSQL 17 instance can be used by providing its SQLAlchemy URL instead.

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e "backend[test]"

$env:TRACE_BITE_DB_PASSWORD = [guid]::NewGuid().ToString("N")
docker compose up -d --wait db
$env:TRACE_BITE_DATABASE_URL = "postgresql+psycopg://trace_bite:${env:TRACE_BITE_DB_PASSWORD}@127.0.0.1:55432/trace_bite"

.\.venv\Scripts\python -m alembic -c database/alembic.ini upgrade head
.\.venv\Scripts\python -m alembic -c database/alembic.ini check
.\.venv\Scripts\python -m database.seeds.seed
.\.venv\Scripts\python -m pytest -q
```

For Bash, create the environment with `python3 -m venv .venv`, use `.venv/bin/python`, and export the two variables. Use the same password when reconnecting to an existing Compose volume. The seed is transactional, serialized and idempotent for its dataset version. The initial seed refuses a populated schema. `downgrade base` drops the schema and fixture data. Use it only in a disposable database.

SQLAlchemy models live under [persistence/models](backend/src/trace_bite/persistence/models). The initial Alembic revision is a frozen schema migration. The second revision adds PostgreSQL triggers for recorded history and review. Alembic's metadata check is complemented by live integrity tests for trigger and constraint behavior. [Alembic autogeneration](https://alembic.sqlalchemy.org/en/latest/autogenerate.html)

## Entity relationships

```mermaid
erDiagram
    USERS ||--o{ USER_ROLES : holds
    ROLES ||--o{ USER_ROLES : grants
    USERS ||--o{ ORGANISATION_MEMBERSHIPS : joins
    ROLES ||--o{ ORGANISATION_MEMBERSHIPS : scopes
    ORGANISATIONS ||--o{ ORGANISATION_MEMBERSHIPS : records
    ORGANISATIONS ||--o| RESTAURANTS : identifies
    ORGANISATIONS ||--o| SUPPLIERS : identifies
    RESTAURANTS ||--o{ BRANCHES : operates
    BRANCHES ||--o{ BRANCH_ASSESSMENTS : records
    BRANCHES ||--o{ FOOD_ITEMS : offers
    FOOD_ITEMS ||--o{ RECIPE_VERSIONS : changes
    RECIPE_VERSIONS ||--o{ RECIPE_INGREDIENTS : contains
    INGREDIENTS ||--o{ RECIPE_INGREDIENTS : appears_in
    SUPPLIERS ||--o{ SUPPLIER_PRODUCTS : offers
    INGREDIENTS ||--o{ SUPPLIER_PRODUCTS : classifies
    BRANCHES ||--o{ BRANCH_SUPPLIER_VERSIONS : sources
    SUPPLIER_PRODUCTS ||--o{ BRANCH_SUPPLIER_VERSIONS : supplies
    SUPPLIER_PRODUCTS ||--o{ PRODUCT_BATCHES : groups
    BRANCHES ||--o{ PURCHASE_ORDERS : orders
    PURCHASE_ORDERS ||--o{ PURCHASE_REVISIONS : revises
    SUPPLIER_PRODUCTS ||--o{ PURCHASE_REVISIONS : orders
    DELIVERIES ||--o{ DELIVERY_REVISIONS : revises
    PRODUCT_BATCHES |o--o{ DELIVERY_REVISIONS : traces
    DELIVERY_REVISIONS ||--o{ DELIVERY_RECIPIENTS : distributes
    BRANCHES ||--o{ DELIVERY_RECIPIENTS : receives
    PURCHASE_ORDERS |o--o{ DELIVERY_RECIPIENTS : reconciles
    PERSONS ||--o{ CASES : describes
    CASES ||--o{ COMPLAINTS : receives
    COMPLAINTS ||--o{ CONSENT_EVENTS : authorizes
    CONSENT_EVENTS ||--o| DEVICE_LOCATION_HINTS : permits
    EVIDENCE_SOURCES ||--o| COMPLAINTS : preserves
    EVIDENCE_SOURCES ||--o{ EVIDENCE : originates
    EVIDENCE ||--o{ EVIDENCE_VERSIONS : revises
    EVIDENCE_VERSIONS ||--o{ FIELD_PROVENANCE : locates
    EVIDENCE_VERSIONS ||--o{ EVIDENCE_ISSUES : flags
    EVIDENCE_VERSIONS ||--o{ SYMPTOM_OBSERVATIONS : supports
    EVIDENCE_VERSIONS ||--o{ FOOD_EXPOSURES : records
    SYMPTOMS ||--o{ SYMPTOM_OBSERVATIONS : classifies
    EVIDENCE_SOURCES ||--o| HOSPITAL_REPORTS : preserves
    EVIDENCE_SOURCES ||--o| LABORATORY_REPORTS : preserves
    LABORATORY_REPORTS ||--o{ LABORATORY_TEST_RESULTS : contains
    LABORATORY_SAMPLES ||--o{ LABORATORY_TEST_RESULTS : examined_in
    EVIDENCE_VERSIONS ||--o{ LABORATORY_TEST_RESULTS : attributes
    CASES ||--o{ DUPLICATE_CASE_MATCHES : may_duplicate
    DUPLICATE_CASE_MATCHES ||--o{ DUPLICATE_CASE_DECISIONS : reviewed_by
    INVESTIGATIONS ||--o{ INVESTIGATION_CASES : includes
    CASES ||--o{ INVESTIGATION_CASES : participates
    INVESTIGATIONS ||--o{ INVESTIGATION_EVIDENCE : links
    EVIDENCE_VERSIONS ||--o{ INVESTIGATION_EVIDENCE : contributes
    CATALOG_RELEASES ||--o{ SCIENTIFIC_REFERENCES : contains
    CATALOG_RELEASES ||--o{ ANALYSIS_RUNS : informs
    INVESTIGATIONS ||--o{ ANALYSIS_RUNS : evaluates
    ANALYSIS_RUNS ||--o{ RUN_CASES : pins
    ANALYSIS_RUNS ||--o{ RUN_EVIDENCE : pins
    INVESTIGATIONS ||--o{ CONTAMINATION_HYPOTHESES : considers
    CONTAMINATION_HYPOTHESES ||--o{ HYPOTHESIS_RANKINGS : compares
    ANALYSIS_RUNS ||--o{ HYPOTHESIS_RANKINGS : orders
    HYPOTHESIS_RANKINGS ||--o{ HYPOTHESIS_EVIDENCE : cites
    ANALYSIS_RUNS ||--o{ RECOMMENDED_ACTIONS : proposes
    INVESTIGATIONS ||--o{ GOVERNMENT_REPORTS : owns
    GOVERNMENT_REPORTS ||--o{ REPORT_VERSIONS : revises
    REPORT_VERSIONS ||--o| REPORT_REVIEWS : gates
    REPORT_REVIEWS ||--o{ REPORT_DELIVERIES : authorizes
    REPORT_DELIVERIES ||--o{ REPORT_DELIVERY_EVENTS : logs
    USERS |o--o{ AUDIT_EVENTS : acts
```

## Data dictionary

Entity tables use opaque UUID primary keys unless indicated. Link tables use the listed composite primary key. Every domain table has `is_synthetic`. Time instants are PostgreSQL `timestamptz`. Trace quantities use exact decimal types. Normalized facts use columns and relationships. JSONB holds original structured submissions, field values with heterogeneous types, analysis manifests and immutable report snapshots.

| Table or group | Row meaning and key constraints |
| --- | --- |
| `users`, `roles`, `user_roles` | Unique account handles, role code primary keys, and user/role join keys. Deactivate account identities while retaining attribution. |
| `organisations`, `organisation_memberships` | Unique organisation code, allowed kind, and historically scoped membership keyed by organisation/user/role/effective start. |
| `restaurants`, `branches`, `branch_assessments` | Restaurant has one restaurant-kind organisation. Branch codes are unique per restaurant. Check coordinate bounds. Assessment history records kind, author, observation and recording times, verification and next review. Corrections can reference a previous assessment of the same branch and kind. |
| `food_items`, `recipe_versions`, `ingredients`, `recipe_ingredients` | Item name is branch-scoped, ingredient name is unique, recipe revision is unique per item, and recipe ingredient joins have a recipe/ingredient primary key and optional positive quantity/unit pair. |
| `suppliers`, `supplier_products`, `branch_supplier_versions` | Supplier-kind organisation, product codes scoped to supplier, product ingredient link, and branch/product/revision histories for supplier changes. |
| `product_batches` | Product/batch label is unique. Supplier follows from the product. Origin uses explicit presence state. |
| `purchase_orders`, `purchase_revisions` | Order reference unique per branch, revision unique per order, with dated product, quantity and unit. |
| `deliveries`, `delivery_revisions`, `delivery_recipients` | Unique delivery reference, dated revision with product-consistent batch, and one recipient per branch per revision. A linked purchase must belong to the recipient. Missing purchase evidence leaves a nullable link with its own state. |
| `persons`, `cases`, `complaints` | Pseudonym only, case episode with clinical status, complaint with scoped original source and a separate user-facing lifecycle status. |
| `consent_events`, `device_location_hints` | Timestamped consent decision with notice version and purpose. Optional coarse device hint keyed to a granted consent. Exposure location is stored independently. |
| `symptoms`, `symptom_observations`, `food_exposures` | Symptom vocabulary, per-version occurrence and approximate onset, and independent exposure records with venue, optional branch/item and approximate consumption. An item must belong to the stated branch. |
| `hospital_reports`, `laboratory_reports` | Structured headers tied to a single original source of the corresponding type. Hospital report diagnosis is attributed as suspected. |
| `laboratory_samples`, `laboratory_test_results` | Lab-scoped sample reference, sample type and optional origin links. Results point to the submitted report, sample and evidence revision. Different reports can record conflicting results. |
| `evidence_sources`, `evidence`, `evidence_versions` | Source holds original JSON or a private object key. Professional source organisation must match its intake kind. Evidence has a stable ID and optional case. Revision number, review disposition, attribution and reason are stored separately. |
| `field_provenance`, `evidence_issues` | Versioned field locator, raw value, normalized value, transform version and presence. Issues distinguish missing fields, unknowns and unresolved references; contradiction issues link two distinct evidence versions. |
| `duplicate_case_matches`, `duplicate_case_decisions` | Canonically ordered unique candidate pair and independently numbered resolution decisions. A merge names the retained side and leaves both source episodes intact. |
| `investigations`, `investigation_assignments`, `investigation_cases`, `investigation_evidence` | Case definition and status, role-scoped assignment, revised membership classification, and accepted evidence links keyed by investigation and evidence version. |
| `catalog_releases`, `scientific_references` | Unique catalog version, scoped citation key, source URL, topic, agent and review state. Source catalog and evidence have separate tables and lifecycles. |
| `analysis_runs`, `run_cases`, `run_evidence` | Numbered run per investigation, pinned catalog, algorithm configuration and registry manifest. Composite FKs constrain frozen memberships and evidence to that investigation. |
| `contamination_hypotheses`, `hypothesis_rankings`, `hypothesis_evidence` | Candidate explanation, nullable rank and probability by run/hypothesis, and versioned support, contradiction or context with an evidence group. FKs constrain citations to the run's evidence. |
| `recommended_actions` | Ordered investigation objectives per run with human-facing feasibility and rationale. |
| `government_reports`, `report_versions`, `report_reviews` | Stable report identity, investigation-consistent run, immutable versioned snapshot, predecessor, and separately attributed review decision. Earlier versions remain available. |
| `report_deliveries`, `report_delivery_events` | One simulated delivery identity per approved version and sandbox recipient. A completed delivery has a timestamp and unique receipt. Event history records attempts and transitions. |
| `audit_events`, `seed_runs` | Append-only audit with actor, action, typed resource, outcome and request reference. The seed ledger makes repeat fixture loads a no-op. |

## History, uncertainty and deletion

- Use half-open effective intervals `[effective_from, effective_to)` and a separate `recorded_at`. To answer a point-in-time query, filter by effective interval and recorded cutoff, then choose the latest recorded revision for each logical object. Supplier lookup uses branch and product together, so parallel suppliers can remain visible. A correction may overlap a previous assertion. Frozen analyses use pinned revision IDs and never reselect current facts. Write child rows, such as recipe ingredients or delivery allocations, with the parent revision in one transaction.
- `missing` means a source omitted the field, `unknown` means the source or analyst explicitly could not determine it, `negative` or `absent` records an explicit finding, and `unverified` describes review state. `pending` and `inconclusive` remain separate laboratory outcomes. Store internally invalid original dates in the source object and flag them instead of violating canonical time bounds.
- Foreign keys use `RESTRICT`, including composite scope and subtype checks. Retire branch, organisation and user identities rather than deleting their history. Triggers guard updates and deletes on recorded observations, revisions, links, report reviews and audit history. The retention workflow for permitted future data requires a privileged, audited redaction procedure. Device hint retention is separable from append-only consent history.
- Indexes support referenced identities and high-volume paths for effective histories, dated exposures, deliveries by batch, catalog topics and audit history. Primary and unique constraints also supply indexes. Composite FKs enforce recipient/purchase, product/batch and investigation/report consistency. [PostgreSQL constraints](https://www.postgresql.org/docs/17/ddl-constraints.html)
- Access to protected data still needs the assignments, scoped service identities and authorization layer in the [security design](SECURITY_DESIGN.md). Application services will enforce object access, legal state transitions, reviewed source linking, run-wide deduplication and atomic assembly of frozen snapshots.
