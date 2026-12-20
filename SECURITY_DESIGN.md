# Security and privacy design

Team 59 · Foodborne Outbreak Investigator · Architecture v1.0

This design supports synthetic academic use. Access to authorized de-identified records requires documented approval, agreed handling rules and validation of the intended deployment. The [master specification](MASTER_PROJECT_SPEC.md) defines SAFE-01–03; the [API specification](API_SPECIFICATION.md) applies these rules at each route.

## Trust boundaries

```mermaid
flowchart LR
    Browser["Untrusted browser"] -->|Same-origin HTTPS| Edge["Web edge and request limits"]
    Mock["Scoped hospital fixture client"] -->|Sandbox bearer credential| Edge
    Edge --> API["FastAPI authentication, object policy and CSRF checks"]
    API --> DB[("Private database with scoped service roles")]
    API --> Q[("Private upload quarantine")]
    Q --> Extract["Resource-limited extraction worker without egress"]
    Extract --> DB
    DB --> Worker["Authorized workflow and analysis worker"]
    Catalog[("Reviewed scientific index")] --> Worker
    Worker --> Release["Human review and redaction gate"]
    Release --> Files[("Private approved artifacts")]
    API --> Files
    Release --> Inbox["Assigned simulated academic inbox"]
    API --> Audit[("Restricted audit records")]
    Worker --> Audit
```

## Roles and resource policy

| Role | Granted resources and actions |
| --- | --- |
| Individual complainant | Create a complaint through a temporary intake session. Redeem its receipt and access only that complaint's status, prompts and responses. Read the public verified advisory projection. |
| Restaurant representative | Maintain own organization and branches, review their inspections and verification status, reconcile purchases and view deliveries addressed to their branches. |
| Supplier representative | Maintain own identity, products, batches and deliveries. Use the minimal recipient directory projection to reference a destination. |
| Hospital representative | Submit files or structured evidence for own organization and view own acknowledgement, permitted original and addressed evidence requests. |
| Laboratory representative | Submit sample results or amendments for own organization and view own submissions and addressed evidence requests. |
| Platform investigator | Read and analyze assigned investigations, or triage only explicitly granted queues. Review evidence, append corrections, resolve entities, request evidence and draft reports. Access originals requires a scoped source grant. |
| Platform administrator | Manage permitted memberships and assignments. Investigation access or review requires a separate scoped grant. Admin grant changes are audited. |
| Platform reviewer capability | A distinct human authorization grant for approving report versions, delivering approved versions, documenting attributed external findings, or publishing approved catalog/advisory entries within the applicable scope. Report approver differs from the version's author. |
| **Simulated Government Reviewer (Academic)** | View assigned sandbox inbox items and approved redacted versions, submit simulated inspection or sampling feedback and see its acknowledgement. Every relevant screen, export and receipt displays the academic simulation label. |
| Simulated hospital client | Scoped, revocable fixture credential for one sandbox organization and submission route. |

Gate each request and job on action, current membership, target ownership, case assignment and resource state. Apply authorization in application services and repository filters, including search, counts, nested routes, provenance, documents, downloads and job polling. Resolve both sides of a link or merge before altering it. Grant route capabilities explicitly and deny by default. Use uniform scoped `404` responses for missing or out-of-scope objects. [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)

Use separate database identities for migrations, API, dispatch/analysis and extraction. Limit extractors to claimed job input and append-only extraction results through a narrow data-access adapter. Use scoped storage mounts, no public database port in the default Compose profile, and no direct browser access to storage. Worker commands carry purpose, resource references and the initiating principal or a narrowly scoped system grant. Reauthorize current scope before acting on queued work and immediately before release.

## Identity and session handling

- Seed fictional staff accounts with unique credentials supplied outside the repository. Use an established password hashing implementation with Argon2id and rate-limit failed authentication. Rotate sessions at login and privilege changes; revoke on logout, role removal or credential reset. Use idle and absolute expiry. Require stronger authentication and operational review if the prototype later accepts authorized data.
- Browser cookies use `Secure`, `HttpOnly`, and `SameSite=Lax` over same-origin HTTPS. Use a session-bound CSRF token and validate Origin on state-changing operations. Avoid browser persistent storage for credentials. Establish separate intake, complaint and staff session contexts and prioritize explicit principal selection on any shared route. [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) · [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
- Issue high-entropy opaque complaint receipt secrets from a standard secure random source. Keep verification digests at rest, limit attempts, compare with a constant-time library operation and scope redeemed sessions to one complaint. Present the secret once, with a short-lived encrypted replay record for the original intake attempt. Put it in neither URLs nor logs. Store mock API credentials similarly and enforce explicit expiry and revocation.
- Store secrets in Compose secrets or ignored local files with restricted access. Use established TLS and cryptographic libraries. Keep protected data off external analytics, remote tile services and external model APIs.

## Evidence threats and controls

| Threat or failure | Control |
| --- | --- |
| Cross-organization evidence exposure | Validate server-side ownership and assignments for reads, lists, downloads and IDs linked by commands. Test access to adjacent IDs, revoked grants and mismatched parents. |
| Unsafe or oversized PDF/text upload | Authenticate staff first. Limit submissions by size, page count, parse time and CPU/memory. Verify allowed extension, media type and content, use server-generated storage paths, and quarantine until validation. Reject unsupported or encrypted PDFs with a safe code. Never execute embedded actions, render originals inline or fetch linked resources. |
| Parser compromise or resource exhaustion | Isolate the parser under a non-root identity with constrained filesystem writes, job-scoped input and blocked internet egress. Apply limits before any OCR or extraction. Invalid or unreadable files remain quarantined or marked for manual review. |
| Replayed writes or inconsistent job completion | Scope idempotency, apply uniqueness constraints and version preconditions, use durable leases and verify the lease before committing results. Approval and inbox delivery require current permission and report state. |
| Untrusted text shown in workbench or exports | Escape complaint text, extraction text and review notes for browser and report contexts. Use approved reference links and configured report templates. Enforce a restrictive content security policy and avoid rendering submitted HTML. |
| Accidental exposure via maps, exports or notifications | Keep optional device location separate and coarse. Use exposure geography with approved aggregation and small-cell suppression for release. Use local map assets and deliver reports inside the sandbox only. |
| Loss of historical evidence or audit trails | Append versions with stable IDs, actor, timestamp and reason. Link raw source provenance and retain report manifests. Limit update privileges on audit records, back up private storage and database consistently, and test restoration. |
| Wrong or misleading investigation claim | Expose provenance, contradictions and missingness. A human platform reviewer must approve dissemination. Externally confirmed status requires a documented external determination. Simulated feedback remains identified as simulated. |

Upload controls follow the recommended defense-in-depth approach for document intake. [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html)

## Privacy by data surface

| Surface | Minimization and access |
| --- | --- |
| Complaint | Capture the minimum questionnaire data. Approximate device location is opt-in with a one-time request and manual fallback. Retain only coarse location and consent metadata when provided. Exposure location is stored separately and supplies the analytical geography. |
| Originals and extracted fields | Store originals and field provenance in restricted evidence storage. Authorized contributor source access is limited to the contributor's organization and eligible files. Return original files as attachments with `nosniff`. Redact direct identifiers in working projections and prohibit them in synthetic fixtures. |
| Investigation workbench | Use pseudonymous case IDs, scoped links and review flags. Render small cells under a configurable suppression policy for any released output. Access to detailed material requires an explicit investigative purpose and grant. |
| Scientific knowledge | Index reviewed scientific material only. Keep case records and query logs containing investigation facts out of the index and reusable datasets. |
| Artifacts and simulated inbox | Redact before PDF and JSON rendering. Strip direct identifiers, raw locations, original links, exact device coordinates, sensitive notes and personal metadata. Use coarse geography, evidence aliases and controlled audience projections. |
| Logs and audit | Record timestamp, actor or system purpose, action, scoped resource ID, outcome and request correlation ID. Include reads of restricted evidence, exports, review and delivery. Omit credentials, free text, coordinates, documents and raw request bodies. Restrict audit access independently. |

Encrypt backups and protected storage via deployment controls, and restrict their restoration environments. Before accepting any permitted real records, agree on a retention schedule, authorized deletion and legal hold policy, backup expiration and incident ownership. Design purging to remove original blobs and derived private material on policy authorization while preserving permitted minimal audit metadata and recording which snapshots lost source access. For the academic demo use resettable synthetic fixtures. Set and test concrete upload, timeout, session and suppression limits during implementation.

## Approval and security verification

Require an assigned platform reviewer to inspect evidence references, uncertainty labels, redaction results and audience eligibility before release. Compute both exports from one approved immutable snapshot. Restrict delivery to configured sandbox recipients. Label every release as an academic prototype and keep the mock government role distinct from platform reviewers.

Use Pytest for allow/deny policy matrices, repository isolation, CSRF, wrong-organization and wrong-parent queries, upload checks, job replay and release gating. Use Playwright for one-time location consent and denial, receipt recovery, contributor and reviewer roles, sandbox feedback and download parity. Inspect PDF text and metadata and validate the JSON report schema for leaks. Test backup and restore with synthetic records before accepting authorized data.
