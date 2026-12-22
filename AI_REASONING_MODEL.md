# Explainable hypothesis reasoning

The investigator workbench generates source explanations and group-level clinical compatibility profiles from authorised evidence. It keeps separate rankings for these two dimensions. Each saved run pins evidence versions, case groups, registry links, inspection references, catalog release, and configuration. The synthetic evaluation keys are outside model inputs.

## Operational scoring

The model uses relative ordinal points from the [versioned rule configuration](backend/src/trace_bite/reasoning_config.json). A candidate is identified by a stable category and entity key. Named food, recipe ingredient, restaurant setting, supplier and lot candidates arise from documented exposure and trace records. Water, preparation, storage, cross-contamination, multiple-source, unrelated and unknown explanations remain available for review. Profiles come from the cited scientific catalog when observed symptoms, timing, or an attributed result make them relevant.

For each candidate, observations are grouped into exposure, clinical, laboratory, comparison study, inspection context and unresolved contradictions. Within a group the strongest positive and strongest negative points are retained and bounded by that group's cap. The sum of those group contributions determines the ordinal ranking, with ties preserved. Clinical-profile symptom, timing, food and laboratory signals share one dependency block to avoid treating multiple observations from the same clinical pattern as independent. Mere existence of an inspection is context. A study contributes only when verified comparison documentation is available and its documented exposure matches the candidate.

Positive and negative results referring to the same specimen are shown together. A conflicted specimen contributes no points. Limited negative results have a bounded contribution. Dated lots provide possible use paths. Supplier relationships alone cannot pass the corroboration gate. Source attribution requires corroboration from multiple evidence groups, including a reviewed attributed result or a relevant comparative association. Candidate rankings support the investigation process and preserve the distinction among clinical, epidemiological, traceback and testing evidence. [CDC outbreak investigation guidance](https://www.cdc.gov/foodborne-outbreaks/outbreak-basics/investigation-steps.html)

Each candidate includes contributing and contradictory version IDs, missing evidence, source references, named evidence groups, and dated supply paths. The explanatory text is a template generated from those saved fields. The system labels uncalibrated points as ordinal and leaves posterior probabilities empty. Candidate caps and alternative explanations are explicit.

## Bayesian experiment model

The separate [finite categorical evaluator](backend/src/trace_bite/bayesian_reasoning.py) implements exact Bayesian updating for an explicitly supplied, mutually exclusive state space H. An illustrative design could partition an investigation into dominant batch source, dominant local source, multiple sources, and unresolved/other. These disjoint states are distinct from the overlapping hypotheses in the operational workbench.

For each conditionally independent block j, define a normalized categorical table Lⱼ(y | H). The categories in a block are joint observations. For example, symptoms, diagnosis and a sample result associated with one person may be represented by **one** joint outcome rather than three factors. Unobserved blocks sum to one. With prior π(H), the evaluator weights each state by π(H) × ∏ Lⱼ(yⱼ | H) and normalizes across H. It uses log-space arithmetic and rejects incomplete, non-normalized, or collectively impossible likelihoods. [Stanford notes on Bayesian networks and Bayes rule](https://web.stanford.edu/class/archive/cs/cs221/cs221.1192/2018/lectures/bayes1-6pp.pdf)

The shipped scientific catalog provides descriptive compatibility ranges and references. It does not provide calibrated likelihood tables or source priors for this project. The probability tables in the tests are explicitly illustrative and are never used to assign a probability to an investigation. A future calibration effort would need a separate, justified study of the population, observation model and dependencies.

## Sensitivity and verification

Saved analyses perturb the ordinal ordering using six labelled counterfactuals. These favor unresolved alternatives, reduce reliance on reviewed positive findings, remove supplier and batch linkage support, and test illustrative new supportive, contradictory or previously missing observations. Each scenario includes score changes, rank changes and leading candidates. These perturbations explore ranking stability and carry no estimated probabilities.

The PostgreSQL tests exercise all six synthetic investigations using the same scoped evidence paths as the application. They verify that results remain attributable, that sparse evidence can produce an insufficient-evidence outcome, that scope checks protect saved results and that repeating the same inputs reuses the earlier run. Synthetic verification does not establish real-world clinical or epidemiological performance.

Open **Compare and save hypotheses** from an assigned investigation, or send an authenticated POST to `/api/v1/investigations/{id}/hypothesis-runs` with an empty JSON object. An optional `study_id` references a documented comparison in the same investigation. Read immutable results at `GET /api/v1/investigations/{id}/hypothesis-runs/{run_id}`.
