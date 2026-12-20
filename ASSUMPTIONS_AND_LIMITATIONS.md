# Assumptions and limitations

These planning assumptions guide the prototype. Changes to requirements follow the process in [MASTER_PROJECT_SPEC.md](MASTER_PROJECT_SPEC.md).

## Assumptions

| Area | Planning assumption | How to validate it |
| --- | --- | --- |
| Participants | Authorized organizations can exchange the relevant records in the modeled workflow. Demo access uses seeded roles and fictional organizations. | During Phase 1, review a role-to-record access matrix and test scope boundaries. |
| Evidence | Synthetic records are the default. Authorized de-identified records require a recorded approval and an agreed handling process before use. | Review fixture contents and data authorization before intake. |
| Identity | Source systems can reuse batch labels or organization names. A canonical ID needs source context and ambiguous matches require human review. | Exercise reused labels, aliases and incomplete vendor information in fixture data. |
| Time and place | Exposure and onset times can be approximate. Device location is optional, approximate and separate from exposure location. | Test date-only entries, intervals, missing times and differently located devices and meals. |
| Extraction | Initial uploads are text-readable PDF or text files and supported structured payloads. Scanned uploads are addressed through DATA-05. | Check the accepted upload contract and preserve originals and field locations for supported formats. |
| Scientific references | Team 59 can review and version public health references. Jurisdiction-specific policies and deployment settings require a later decision. | Identify the source, snapshot date, applicability and reviewer for each catalog entry. |
| Feedback | Inspection and sampling results arrive as human-submitted or simulated evidence. An authorized reviewer can document an external finding. | Link feedback to an investigation and confirm the original report remains accessible after reassessment. |

## Limitations and expected handling

| Limitation | Expected handling |
| --- | --- |
| Complaints may reflect recall, selection or reporting bias, and incomplete ascertainment. | Display case definitions, available denominators, unknown counts and limitations alongside statistics. |
| Symptom overlap and broad exposure intervals can support multiple hypotheses. | Keep compatible alternatives and return insufficient evidence when ranking would be misleading. |
| Missing delivery records can leave several plausible paths. | Mark gaps and display attributed paths. Keep a missing trace link distinct from evidence against a hypothesis. |
| A laboratory result has sample, time and method context. | Preserve those fields with the result and route contradictions or uncertain interpretations to review. |
| Sparse data and correlated evidence limit quantitative inference. | Publish model assumptions and sensitivity checks when using a probabilistic model and withhold unsupported probabilities. |
| Extracted fields and entity links can be wrong. | Preserve the original, expose provenance and record human corrections as revisions. |
| The demonstration has no operational validation or legal authority. | Label reports as academic prototype outputs and send them only to the simulated inbox. |

## Decisions to settle before implementation

- Select the stack, hosting target, identity strategy and storage model in Phase 1.
- Agree on upload limits, retention and deletion procedures, and review responsibilities before accepting evidence.
- Define clustering parameters and the essential ranking rubric before Phase 3 fixture verification. Track configuration and version in report inputs.
- Agree on catalog coverage and the approval policy for advisory references before showing them to reporters.
