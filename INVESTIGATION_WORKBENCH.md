# Evidence integration and candidate investigation

Prompts 9–10 · Team 59 academic prototype

Open **Investigator workspace** using an assigned investigator account. The synthetic demo investigator has access to the six seeded reviews. Open a review to see evidence, source versions, observed exposures, contradictions and likely duplicate records. The synthetic intake queue can link new complaint or professional evidence to an assigned review. Investigation views omit device location hints.

## Evidence and identity review

The read model preserves original observations, reported precision, source IDs and document references. It normalizes known timestamps to UTC, validates coordinates, normalizes symptom aliases, and converts supported units. It keeps omitted fields, unknown values, negative laboratory observations and unverified records distinct.

Explicit registry IDs and unique exact matches provide identity links. Similar names and ambiguous exact matches enter review. Investigators can retain uncertainty, record a resolution or select an eligible candidate. Conflicting laboratory findings, disjoint time reports about the same described meal, inconsistent supplier revisions and missing batch references stay visible.

Reports already attached to the same canonical case count together. For distinct case IDs, shared pseudonyms, onset timing and recorded meal similarity produce explainable duplicate candidates. Only a reviewed merge combines them in analysis. Evidence records and review history remain available. Seven labelled synthetic matching examples are used only by tests.

## Candidate detection and tracing

Choose the time window, geography radius, symptom similarity threshold and minimum group size in **Candidate detection and tracing**. Pairwise-compatible groups are candidates for review. A time-and-location signal is distinct from an exposure shared by all members. Isolated and unresolved records remain visible. An optional documented comparison uses equal historical reporting windows and reports observed counts and historical means.

Dated exposures link to recipes, suppliers, ingredients and deliveries that could apply at the observed time. Approximate intervals can retain multiple recipe revisions. Delivery records and candidate use have separate edges. Trace backward from a scoped case or forward from an investigation-linked batch to recipient branches. Dashed edges show uncertain relationships and the text table exposes attributed graph edges and paths. The graph uses NetworkX and Cytoscape.js. [Cytoscape.js documentation](https://js.cytoscape.org/)

The onset curve counts cases with a known UTC onset day and shows uncertain days separately. The analysis reports interval compatibility with cited scientific references and keeps preparation, storage, water, handler-related and unrelated explanations open.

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
| `POST /{id}/studies` | Record a documented cohort or case-control table with a verified scope-limited reference. |
| `POST /{id}/analysis` | Compute candidates, compatibility, counts, optional comparative statistics, and a graph. |
| `GET /{id}/trace?case_id=…` or `?batch_id=…` | Inspect one bounded backward or forward trace. |

The study request includes `design`, `evidence_version_id`, population and case/exposure definitions, four cell counts and a completeness flag. Pass the resulting `study_id` to analysis. Both designs can report conditional odds ratios and Fisher's exact test when the margins support them. Attack rates and relative risk require a documented complete cohort. The result names its confidence interval methods and represents unbounded estimates explicitly. [CDC field epidemiology guidance](https://www.cdc.gov/field-epi-manual/php/chapters/analyze-interpret-data.html) · [SciPy contingency methods](https://docs.scipy.org/doc/scipy/reference/stats.contingency.html)

For a historical comparison, pass a `baseline` with `evidence_version_id`, `coverage_start`, `window_end`, `window_days` and `prior_windows`. The workbench computes analysis views on demand. Synthetic evaluation labels are separate from runtime inputs. Formal hypothesis ranking, approval, versioned reports and simulated delivery are separate workflows.
