# Foodborne Outbreak Investigator

Team 59 · Academic prototype · Requirements baseline v1.0

## Purpose and authority

Build a decision-support platform that links suspected illness reports to food exposures, reconstructs supply chains, compares plausible contamination hypotheses and produces reviewable reports for a simulated food safety agency. The platform has no government affiliation or regulatory authority.

This specification governs subsequent phases. The checklist tracks verification, the scope document sets release boundaries, the roadmap sets delivery order, and the status document records progress. If they conflict, this specification governs. Phase 0 delivers documentation only.

Use the IDs below in implementation issues, verification evidence and change proposals. Keep each ID stable. A proposed change must record the affected IDs, rationale, impact and acceptance changes. Obtain Team 59 approval before changing the baseline, record the decision in the revision history, and update affected companion documents in the same change. Retain retired IDs and their disposition in the checklist.

## Actors and core workflow

| Actor | Permitted prototype workflow |
| --- | --- |
| Individual reporter | Submit a complaint and access its status and follow-up through a scoped receipt. View verified advisories where available. |
| Restaurant or supplier contributor | Register and maintain records for their own organization. |
| Hospital or laboratory contributor | Submit evidence and view acknowledgements and authorized evidence requests for their own organization. |
| Investigator | Review submissions, resolve entities, trace supply chains, evaluate clusters and draft reports within assigned investigations. |
| Reviewer | Approve reports, record documented external determinations and approve advisory references. |
| Simulated agency recipient | Receive approved reports in a sandbox inbox and return simulated inspection or sampling findings. |

Intake → preserve source → validate and normalize → link evidence → investigate → review and export → record feedback → reassess and publish a new version. Keep submission IDs, canonical entity IDs, investigation IDs, evidence IDs and report versions distinct. Link records explicitly so that corrections and duplicate submissions remain traceable. Scientific references have their own versioned store.

## Essential requirements

| ID | Requirement | Measurable acceptance criteria |
| --- | --- | --- |
| REG-01 | Register restaurants with name, stable unique ID, address, geographic coordinates and branch identities. | Register a two-branch restaurant and retrieve each branch by ID with its own address and coordinates. Reject reuse of a branch ID. |
| REG-02 | Maintain hygiene, sanitation and cleanliness records, inspection history and verification status, plus preparation and storage practices. | Record two inspections and a practice change. Show the responsible actor, status and effective dates for both historical and current records. |
| REG-03 | Maintain versioned menus, recipes, ingredient-to-supplier associations and purchases. Record deliveries with date, quantity, unit and batch number or an explicit unknown. | Replace a supplier and change a recipe for a menu item. Retrieve the old and new links as of their respective dates and reconcile a fixture purchase with its recorded deliveries. |
| REG-04 | Support periodic verification and event-based updates to suppliers, recipes, purchases and deliveries. | When a review date passes, surface the record as due. Each of the four update events creates a dated revision with author and audit entry, preserving the prior version. |
| SUP-01 | Register suppliers with stable identity, location, products, ingredients, batch IDs and batch origins. | Retrieve two batches for one ingredient, each with its own origin and supplier. Disambiguate identical batch labels from different suppliers. |
| SUP-02 | Maintain recipient restaurants, quantities, delivery dates and distribution history. Support forward and backward tracing. | Trace a batch forward to two recipient branches and backward from each delivery to its recorded origin. Retrieve the distribution as of a historical date and flag a missing link. |
| IN-01 | Collect the seven complaint questions below and allow multiple exposures. | Verify all seven questions are present. In a five-person usability check with a single known exposure fixture, median completion is 60–90 seconds from the first question to successful submission. Confirm a two-exposure submission retains both entries. |
| IN-02 | Accept approximate times, unknown answers and unregistered establishments, including home-cooked food and street vendors. | Submit fixtures for an unregistered restaurant, home meal and street vendor. Preserve unknowns and the precision of approximate dates and times. |
| IN-03 | Request consent for a one-time approximate device location with manual fallback. Store device location separately from actual exposure location. | Deny permission and complete submission manually. Grant permission and observe one location request. Supply a different exposure location and verify the investigation uses it for exposure mapping. |
| IN-04 | Generate a unique complaint ID and provide confirmation, status, relevant follow-up and verified advisories where available. | An acknowledged complaint has a unique ID and a scoped receipt. Its owner can view status and answer a follow-up. A second reporter is denied access. Unreviewed advisory entries are hidden and an approved source is shown when available. |
| IN-05 | Accept hospital evidence through original document uploads and structured submissions. Extract symptoms, suspected diagnosis, onset, test results, exposure history and relevant dates. | Ingest a synthetic upload and structured payload. Show each requested field or explicit missing value. Retrieve the original and identify the document or payload location for each extracted field. |
| IN-06 | Accept laboratory reports for food, clinical, water and environmental samples. Extract sample ID, origin, collection date, method, organism, result, batch reference and investigation ID when available. | Ingest a fixture for each sample type and each result state (positive, negative, inconclusive and pending). Preserve originals and provenance, show missing fields, and link valid batch and investigation references. |
| IN-07 | Acknowledge hospital and lab submissions and support authorized evidence requests. | Each successful submission has a receipt and status. An investigator can send a scoped request within the prototype. Only the addressed organization and authorized investigation staff can view it and link a response. |
| DATA-01 | Normalize dates, locations, terminology and units, preserve raw values, and retrieve evidence by ID or relevant linked record, date range and source. | Ingest differently formatted equivalent records. Retrieve both with a filtered query and compare normalized and original values, including timezone or precision when provided. |
| DATA-02 | Resolve restaurant, supplier, ingredient and batch entities. Detect likely duplicate cases with reviewable resolution. | Known aliases resolve to the right canonical entity. Ambiguous matches and possible duplicate cases enter a review queue. A reviewed duplicate counts once while both submissions remain accessible. |
| DATA-03 | Validate evidence and surface missing fields, contradictions and unresolved references. | An impossible date, conflicting result, unknown onset and absent batch link receive distinct flags. Valid unaffected fields remain usable and both sides of a conflict are preserved. |
| DATA-04 | Keep source, field-level provenance, corrections and historical versions. | From a report assertion, follow an authorized link to evidence version, source file or payload field, intake time and transformation or review history. A correction creates a new version with actor, time and reason. |
| SCI-01 | Keep an authoritative scientific reference catalog separate from investigation evidence. Cover symptoms, incubation intervals, food associations, contamination pathways for prevention, and laboratory result interpretation. | Retrieve references by agent or topic with source, reference version or snapshot date and review status. A fixture investigation cites a catalog version. Changing a case record leaves the catalog unchanged. |
| INV-01 | Assess symptom and incubation compatibility at the investigation level and handle overlapping or incomplete evidence. | A fixture produces multiple compatible agents where appropriate. Missing onset yields indeterminate compatibility and an incompatible interval records its reason. No individual diagnosis is produced. |
| INV-02 | Flag candidate outbreaks with temporal and geographical clustering using reproducible criteria. | On labeled synthetic cases, detect the seeded cluster under a recorded window and location rule. Exclude an unrelated case under that rule, explain membership and display missing-location counts. A flag remains a candidate for review. |
| INV-03 | Reconstruct exposures and graph relationships among outlets, foods, ingredients, suppliers, batches and deliveries using relevant historical records. | Demonstrate two locations linked to one batch through dated evidence edges. A later recipe change leaves the earlier trace reproducible. Display competing paths and gaps when the linkage is ambiguous. |
| INV-04 | Compare contamination hypotheses using documented probabilistic reasoning, or a transparent evidence-based ordinal ranking for the essential release as a precursor to INV-07. | A fixture compares a shared food or batch with plausible water, preparation, storage, cross-contamination or unrelated explanations. Show rank, supporting and contradictory evidence, uncertainty and ties. Sparse evidence yields an explicit insufficient-evidence outcome. |
| INV-05 | Recommend inspections, sample collection, laboratory testing and records requests at the level of investigation objectives. Prioritize by expected information gained and feasibility. | For two competing hypotheses, list feasible actions with the evidence gap, hypotheses each could distinguish, and constraints such as availability or turnaround. Include a reason for their order and route actions to authorized humans for decisions. |
| REP-01 | Generate an evidence-linked investigation report with review status and finding labels. | A seeded investigation reports the summary, case and symptom counts, temporal and geographic distributions, suspect foods and ingredients, possible agents, connected restaurants and suppliers, batches, ranked alternatives, supportive and contradictory evidence, uncertainty, gaps and recommended next steps. Unknown categories are explicit and material claims link to evidence. |
| REP-02 | Provide PDF and versioned structured JSON downloads of the same report snapshot. | Export an approved report in both formats. Compare the investigation ID, version, counts, hypotheses and evidence references. The PDF opens correctly, JSON validates against its schema and an unauthorized user is denied both downloads. |
| REP-03 | Incorporate subsequent inspection, sampling and lab evidence and reassess hypotheses with report versioning. | Submit feedback against a released fixture. Reassessment creates a successor with predecessor ID, evidence additions and a ranking or rationale diff. The earlier report and exports remain retrievable as originally approved. |
| SAFE-01 | Preserve privacy through synthetic or appropriately authorized de-identified data, role and organization scoping, access controls and auditability. | Run the demo with synthetic data. Verify cross-role and cross-organization access is denied for records, originals and exports. Audit reads of restricted evidence and report release; omit direct identifiers and device coordinates from exported reports. |
| SAFE-02 | Avoid causal or diagnostic claims from associations. Distinguish suspected, supported and externally confirmed findings. Preserve unresolved alternatives and avoid invented confidence percentages. | A fixture with symptom overlap, a shared meal and a limited negative result keeps plausible alternatives visible. Only a reviewer can record externally confirmed status with a dated, attributed external determination. Generated reports show the academic prototype label. |
| SAFE-03 | Respect stakeholder and regulatory boundaries. Restaurants and suppliers provide records, and the prototype does not issue regulatory notices, penalties, public accusations or communications claiming government authority. | Inspect every notification, report template and recipient route in the demo. Verify contributor views show intake and own records, and report delivery goes only to the simulated destination. |

The seven complaint questions are:

1. Which symptoms did you experience?
2. Approximately when did your symptoms start?
3. What food did you consume?
4. Where did you get or eat it?
5. Approximately when did you consume it?
6. Did anyone else who ate the same food become ill?
7. Is there anything else you would like to add? This response is optional.

## Advanced requirements

| ID | Requirement | Measurable acceptance criteria |
| --- | --- | --- |
| INV-06 | Perform statistical epidemiology for appropriate cohort or case-control investigations. | On known-answer fixtures, compute attack rates and risk ratios for a cohort and odds ratios for a case-control study with a stated interval method. Report denominators, missing observations, study assumptions and suppression when the data do not support estimation. |
| INV-07 | Add defensible Bayesian or other probabilistic hypothesis ranking with uncertainty and sensitivity analysis. | Publish the model assumptions, priors or baseline, evidence dependence treatment and sensitivity results. A known-answer fixture reproduces the expected update and avoids double-counting linked submissions. Withhold displayed probabilities unless their interpretation and validation are documented. Retain the insufficient-evidence outcome. |
| INV-08 | Quantify recommendation priority when a probabilistic model and feasibility data support it. | Rank two fixture actions by expected information gain and feasibility, with a visible change when availability or modeled effectiveness changes. Fall back to the documented ordinal rationale when quantitative inputs are missing. |
| DATA-05 | Extend document extraction to scanned evidence with OCR and human verification. | A scanned synthetic report produces candidate fields with page location and review flags. A reviewer correction is versioned and retains the original image. Unreadable fields remain marked for review. |

## Simulated external integrations

| ID | Requirement | Measurable acceptance criteria |
| --- | --- | --- |
| SIM-01 | Accept structured hospital evidence through a simulated authorized API. | A sandbox fixture credential submits a valid payload and receives a receipt; missing or invalid authorization is denied; replay of the same submission does not create a second case. |
| SIM-02 | Deliver reviewed reports to a simulated government inbox and receive simulated inspection or sampling feedback. | An authorized reviewer sends a specific report version to the mock destination, receives a timestamped receipt and links returned feedback to that investigation. Retry reuses the delivery identity; drafts cannot be sent. |

## Scientific reference starting points

- Use the CDC investigation workflow to distinguish epidemiologic, traceback, and food or environmental testing evidence. [CDC outbreak investigation steps](https://www.cdc.gov/foodborne-outbreaks/outbreak-basics/investigation-steps.html)
- Use published etiologic criteria as a reference for investigation-level compatibility and confirmation review. [CDC etiology criteria](https://www.cdc.gov/foodborne-outbreaks/php/confirming-cause/)
- Use the field epidemiology manual when defining study inputs and interpretation. [CDC acute enteric disease investigation guidance](https://www.cdc.gov/field-epi-manual/php/chapters/acute-enteric-disease.html)

## Revision history

| Version | Change | Decision |
| --- | --- | --- |
| 1.0 | Established initial baseline and acceptance criteria for the six-document planning phase. | Prepared from the Team 59 project brief. Review and approval are tracked in PROJECT_STATUS.md. |
