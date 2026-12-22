# Evidence integration workbench

Prompt 9 · Team 59 academic prototype

Open **Investigator workspace** using an assigned investigator account. The synthetic demo investigator has access to the six seeded reviews. Open a review to see evidence, source versions, observed exposures, contradictions and likely duplicate records. The synthetic intake queue can link new complaint or professional evidence to an assigned review. Investigation views omit device location hints.

## Evidence and identity review

The read model preserves original observations, reported precision, source IDs and document references. It normalizes known timestamps to UTC, validates coordinates, normalizes symptom aliases, and converts supported units. It keeps omitted fields, unknown values, negative laboratory observations and unverified records distinct.

Explicit registry IDs and unique exact matches provide identity links. Similar names and ambiguous exact matches enter review. Investigators can retain uncertainty, record a resolution or select an eligible candidate. Conflicting laboratory findings, disjoint time reports about the same described meal, inconsistent supplier revisions and missing batch references stay visible.

Reports already attached to the same canonical case count together. For distinct case IDs, shared pseudonyms, onset timing and recorded meal similarity produce explainable duplicate candidates. Only a reviewed merge combines them in analysis. Evidence records and review history remain available. Seven labelled synthetic matching examples are used only by tests.

## Investigation API

Routes under `/api/v1/investigations` require a staff session and investigation assignment. Writes use the CSRF header. The SQL projection uses bounded, parameterized queries.

| Route | Purpose |
| --- | --- |
| `GET /` and `POST /` | List assigned investigations and open a scoped candidate review. |
| `GET /intake` | Inspect the limited synthetic inbox. |
| `POST /{id}/evidence-links` and `POST /{id}/intake-window` | Link a selected item or a bounded past synthetic complaint and hospital intake window. |
| `GET /{id}/integration` | Retrieve cases, reconstructed exposures, matches, evidence and issues. Optional `as_of` selects the known-at cutoff. |
| `GET /{id}/evidence` | Filter evidence history by source, case, evidence ID, version ID or submission bounds. |
| `POST /{id}/findings/{finding_id}/review` | Review an issue or link an eligible identity using `expected_revision`. |
| `POST /{id}/duplicates/{candidate_id}/review` | Confirm, separate or defer a pair. A confirmed duplicate requires a retained case ID. |
| `POST /{id}/evidence-relationships` | Attribute a support, contradiction or context relationship between scoped versions. |
