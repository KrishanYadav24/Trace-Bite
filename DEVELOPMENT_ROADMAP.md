# Development roadmap

Phases are dependency gates. There are no calendar commitments. Review [MASTER_PROJECT_SPEC.md](MASTER_PROJECT_SPEC.md) before starting a phase, and update the checklist and status together at its close.

| Phase | Depends on | Work | Exit evidence |
| --- | --- | --- | --- |
| 0 · Baseline | Project brief | Deliver the six planning documents and record proposed assumptions and open decisions. | Six documents present with unique IDs, acceptance criteria, release classes and a consistent phase status. |
| Architecture checkpoint | 0 | Establish the [system architecture](SYSTEM_ARCHITECTURE.md), [API](API_SPECIFICATION.md), [security](SECURITY_DESIGN.md) and [repository](REPOSITORY_STRUCTURE.md) designs. | Architectural coverage of all 35 requirements, including offline investigation and simulated delivery boundaries. |
| 1 · Evidence foundation | Architecture checkpoint | Confirm dependency versions and deployment parameters, agree on access and retention rules, and deliver restaurant and supplier registries, historical change records, evidence storage and audit controls. REG-01–04, SUP-01–02, DATA-04, SAFE-01. | Synthetic history supports a dated trace query, evidence version replay and access-denial checks. Remaining intake and export checks for shared controls carry forward. |
| 2 · Intake and integration | 1 | Build complaint, hospital and lab workflows, extraction review, normalization, matching, duplicate handling and validation. IN-01–07, DATA-01–03, SIM-01. | Complete the questionnaire timing check and ingest fixtures with unknowns, duplicates, conflicting values and all result states. Verify the sandbox credential and replay behavior. |
| 3 · Investigation workbench | 2 | Build the reference catalog, compatibility checks, clustering, graph-based trace views and explainable ranking and recommendations. SCI-01, INV-01–05, SAFE-02. | Reproduce the seeded cluster and trace using versioned inputs. Compare competing explanations and return insufficient evidence for a sparse fixture. |
| 4 · Reporting and feedback | 3 | Add report review, exports, sandbox delivery and linked feedback. REP-01–03, SIM-02, SAFE-03. | Deliver an approved report to the simulated inbox, validate both downloads, submit feedback and compare versions. Complete the remaining cross-phase SAFE-01–03 checks on release paths. |
| 5 · Advanced analysis | 4 | Add scanned report OCR, epidemiological statistics, probabilistic ranking and quantified action prioritization. DATA-05, INV-06–08. | Pass known-answer fixtures, check the fallback behavior and record assumptions, limitations and sensitivity results. |

## Synthetic verification scenarios

| Scenario | Evidence to retain |
| --- | --- |
| Shared batch across two outlets | Complaint, historical recipe and delivery fixture IDs, cluster settings, trace paths, ranking rationale and approved report version. |
| Plausible alternative exposure | Evidence for each explanation, missing information and the recommendation that would best distinguish them. |
| Sparse, inconsistent or duplicated submissions | Missing and conflict flags, merge decision history, case count and insufficient-evidence disposition. |
| Late lab or inspection evidence | Original report, feedback receipt, newly linked evidence, revised assessment and a report diff. |
| Authorization and delivery | Role-based access outcomes for records and exports, plus the mock delivery receipt and retry outcome. |

Use fictional people and businesses in all fixtures. Keep acceptance results linked to scenario inputs, versions and the requirement IDs they verify. Review failed criteria before marking a requirement complete.
