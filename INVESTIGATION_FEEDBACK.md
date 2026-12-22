# Investigation recommendations and feedback

## Decision-support objective

The recommendation engine consumes a persisted, scoped hypothesis run and its unresolved evidence gaps. Recommendations identify missing records, evidence that could distinguish candidates, the responsible stakeholder, qualitative usefulness, practical feasibility, urgency, costs, availability, privacy and limitations. Subjects include dated purchase and batch records, affected and unaffected exposure histories, reviewed laboratory evidence, preparation and storage records, and alternative exposures. Requests for food or environmental evidence are decisions for authorised public-health personnel to assess.

The operational ordinal model has no calibrated hypothesis or action-outcome probabilities. Its deterministic qualitative sort considers usefulness, urgency, feasibility, cost, privacy, record availability, the number of relevant hypotheses, and a stable action identifier. Public-health relevance comes from scoped evidence gaps and the candidate hypotheses each action addresses. Numerical information gain therefore remains null.

An independent mathematical utility supports a justified categorical outcome model. For mutually exclusive and exhaustive hypothesis states H, prior P(H), and action A with outcome likelihood P(O | H, A), it computes expected information gain in bits:

```text
I(H; O | A) = entropy(P(H)) - sum_o P(o | A) entropy(P(H | o, A))
P(o | A) = sum_h P(o | h, A) P(h)
```

Inputs must be normalized probability vectors with a common outcome vocabulary. Unit tests cover a perfect binary discriminator and an independent outcome. The operational recommendation service uses qualitative rules until defensible outcome likelihoods exist.

## Workflow

```mermaid
sequenceDiagram
    actor I as Investigator
    participant A as Analysis service
    participant D as Database
    actor R as Platform reviewer
    actor G as Simulated academic reviewer
    I->>A: Analyze scoped evidence and prepare report
    A->>D: Persist evidence, ranking and version 1
    R->>D: Independently approve version 1
    I->>D: Deliver to academic sandbox
    G->>D: Request additional evidence
    I->>D: Stage reviewed laboratory report or investigation record
    R->>D: Review feedback and accept evidence
    I->>A: Reanalyze with existing model
    A->>D: Save ranking changes and new report revision
    R->>D: Independently review version 2
```

The database stores each analysis, report snapshot, review, simulated receipt, authority request and evidence feedback link. Replays reuse inputs with the same fingerprint, one report version per distinct analysis run, one delivery per recipient/version, and one reanalysis per feedback entry. Evidence with pending or returned feedback is excluded from hypothesis runs. Manual records retain their initial unverified versions and append reviewed versions upon acceptance. Professional intake uses its existing original document and provenance records.

The difference response attributes new and withdrawn evidence version IDs and changes to grouped scoring, including relative changes caused by competing candidates. An unchanged rank can coexist with new evidence or new uncertainty. Reanalysis applies the configured model and previous run options, with no automatic training. Unchanged evidence reuses an existing run and report when applicable. Manual narrative evidence may have no immediate effect on the structured scores.

Sandbox reports contain aggregate counts, generic candidate labels, strengths, recommendations, public scientific references, and count-based ranking-change summaries. Staff-only views retain evidence identifiers and review attribution. Delivery is restricted to synthetic investigations and synthetic sandbox organisations, and requires approval by an assigned reviewer who did not author the version. A returned version remains in history. The application produces JSON reports in this phase, with PDF generation addressed separately.

## API

All routes below are relative to /api/v1. Investigation routes require an assigned investigator or platform reviewer, except decision endpoints which require an assigned platform reviewer. Mutations require authenticated sessions and CSRF tokens.

| Method and route | Request | Result |
| --- | --- | --- |
| GET /investigations/{id}/hypothesis-runs/{run}/recommendations | — | Run ID, qualitative mode and ordered recommendation objects |
| GET /investigations/{id}/reports | — | Versions, evidence requests, recipients and feedback |
| POST /investigations/{id}/reports | run_id | Version, snapshot and reuse status |
| GET /investigations/{id}/reports/{version} | — | Immutable snapshot and review status |
| POST /investigations/{id}/reports/{version}/review | decision, reason | Approved or returned decision |
| POST /investigations/{id}/reports/{version}/deliveries | recipient_id | Simulated delivery and receipt |
| GET /sandbox/inbox | — | Approved reports delivered to the active academic sandbox |
| POST /sandbox/deliveries/{delivery}/requests | kind, summary | Evidence request |
| POST /investigations/{id}/feedback | request_id (optional), evidence_version_id or record (kind, reference, summary) | Pending feedback or reused acknowledgement |
| GET /investigations/{id}/feedback/{feedback} | — | Source and review attribution, ranking difference if available |
| POST /investigations/{id}/feedback/{feedback}/review | decision, reason | Accepted or returned feedback |
| POST /investigations/{id}/feedback/{feedback}/reanalyze | Empty body | Reanalysis difference and resulting report version |

Sandbox routes require the simulated reviewer role and active synthetic sandbox membership. Invalid roles and author self-review return 403, inaccessible scoped records return 404, blocked state transitions or differing repeat decisions return 409, and invalid or unreviewable input returns 422.

## Reproducible synthetic demonstration

Run migrations through revision 0010, seed the synthetic database and configure development demo credentials as described in [setup](APPLICATION_SETUP.md). Use the investigation workbench to select the first synthetic outbreak and save an analysis. Open Recommendations, reports and feedback, prepare version 1, and sign in as synthetic-platform-reviewer to approve. The investigator delivers the approved version to the simulated sandbox. The account syn-sandbox-01-representative can then request relevant additional evidence from its inbox.

Submit a reviewed synthetic laboratory finding through the existing professional intake workflow, stage its evidence version ID in the investigation feedback workspace, and independently accept it as the platform reviewer. Reanalysis is available after acceptance. The verification test uses a synthetic water-related finding attributed to an existing branch. The first run leads with a shared batch candidate; the next leads with a water candidate, attributes the newly reviewed evidence, and creates version 2. Both reports and the originating ranking remain available. These illustrative findings do not establish causation.

```powershell
.\.venv\Scripts\python -m alembic -c database/alembic.ini upgrade head
.\.venv\Scripts\python -m pytest tests/unit/test_recommendations.py tests/integration/test_investigation_workbench.py
```

The integration test verifies review gating, sandbox isolation, evidence exclusion before feedback approval, idempotent delivery, requests and reanalysis, the ranking change and preserved prior report content. A separate manual record test verifies that accepting feedback appends a new version.
