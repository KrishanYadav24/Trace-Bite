# API specification

Team 59 · Foodborne Outbreak Investigator · Proposed API v1

[System architecture](SYSTEM_ARCHITECTURE.md) defines module ownership. [Security design](SECURITY_DESIGN.md) defines resource checks. This document specifies the proposed FastAPI contract. Phase implementation should publish OpenAPI with explicit request, response and error models and generate TypeScript client types from it.

## Protocol

- Routes below use the same-origin `/api/v1` prefix unless stated otherwise. JSON bodies and responses use snake_case. `multipart/form-data` and binary downloads are called out explicitly. Reject undeclared input fields. Do not silently truncate input.
- In schemas, `T[]` is an array, `?` marks an omittable field, `| null` permits null and quoted values are enum literals. IDs are opaque UUIDs except opaque credential secrets and cursor values. Time instants are RFC 3339 with offsets. Version counters are positive integers. All JSON writes send `Content-Type: application/json` except uploads.
- Lists use `?limit&cursor`, with default 25 and maximum 100. Response is `Page<T> = {items:T[],next_cursor:string|null}`. Bind cursors to the normalized filters, scope and deterministic ordering. List routes accept only the documented filters plus pagination. Binary routes and non-list lookups use separate limits.
- Every POST that creates a durable domain resource or launches work requires `Idempotency-Key`. Scope it to the principal, method and normalized route. A replay with matching body, including file bytes for uploads, returns the original result and resource URL. A different body yields `409 idempotency_conflict`. Persist durable uniqueness for revisions generated from feedback, reanalysis for one accepted revision, and deliveries. Return `Location` on creation and accepted asynchronous writes. A replay does not enqueue duplicate work.
- Review decisions and revision writes that use an existing resource version require `If-Match` with the strong ETag from its current representation. Return `428 precondition_required` when missing and `412 stale_revision` when it differs. Return the new ETag on successful state changes. A same-key replay returns the first authorized result before rechecking the historical precondition.
- `202` returns `Accepted = {resource_id:id,job_id:id,status:"queued",status_url:string}` (submission routes add a receipt projection). Clients poll `GET /jobs/{job_id}` using `Retry-After` when provided. A failed job yields a job resource with a safe error code and keeps the original domain ID.
- Sensitive responses set `Cache-Control: no-store`. Error responses conform to RFC 9457. [Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457.html)

### Principals and scope notation

| Code | Principal and server authorization scope |
| --- | --- |
| Public | Anonymous access to published advisory projection or intake bootstrap, with route throttles. |
| C | Individual with an intake-scoped session for submission, or a complaint-scoped session for owner routes. Receipt exchange uses the secret in a JSON body. |
| R / S / H / L | Restaurant, supplier, hospital or laboratory staff. Own active organization and correct membership type. |
| I | Platform investigator assigned to the referenced investigation, or explicitly granted the relevant triage queue. |
| A | Platform administrator with membership and assignment management. Content access requires a separate applicable grant. |
| P | Platform human reviewer with a review grant for that investigation, or the catalog/advisory review grant for that route. |
| G | **Simulated Government Reviewer (Academic)**. Assigned sandbox inbox and deliveries only. |
| M | Scoped simulated hospital client credential for its fixture organization. Sandbox submission routes only. |

Staff and complaint sessions use secure HTTP-only cookies. Require a session-bound CSRF header and validated Origin for cookie-authenticated writes. Login and receipt exchange use strict Origin checks and rate limits. M uses `Authorization: Bearer {credential}`. Route membership, organization ownership, investigation assignment and parent-child relations are checked server-side on each operation. In ordinary scoped requests the server fills actor and organization from the principal. IDs in payloads describe the requested link and never grant access.

## Common shapes

```text
ApproxTime = {precision:"instant"|"hour"|"day"|"range"|"unknown",
              start?:string,end?:string,timezone?:string}
Place = {label?:string,address?:string,locality?:string,
         lat?:number,lon?:number}
Exposure = {food_text?:string,food_unknown:boolean,
            source_type:"registered_restaurant"|"unregistered_restaurant"|"home"|"street_vendor"|"other"|"unknown",
            branch_id?:id,establishment_text?:string,exposure_place?:Place,
            consumed:ApproxTime}
DeviceHint = {consent_granted:true,coarse_lat:number,coarse_lon:number,
              accuracy_m:number,observed_at:instant}
Receipt = {resource_id:id,status:string,received_at:instant}
Revision<T> = {id:id,revision:int,effective_from:instant,
               effective_to:instant|null,recorded_at:instant,data:T}
RevisionInput<T> = {effective_from:instant,effective_to?:instant,data:T,reason?:string}
ProvenanceRef = {evidence_version_id:id,field_path?:string,
                 source_locator?:{page?:int,box?:number[],line_start?:int,
                                  line_end?:int,json_pointer?:string}}
Job = {id:id,kind:string,state:"queued"|"running"|"succeeded"|"failed",
       resource_id:id,result_url?:string,error_code?:string}
```

Normalize supported date forms to intervals and represent unknowns explicitly. Known times require a valid local or offset timestamp consistent with precision. A supplied interval must be ordered. Device hints are optional and separate from exposure places. For catalog and report claims scope the returned provenance fields to the caller; artifact references can use redacted evidence aliases.

## Access and intake

| Route | Auth | Request | Success |
| --- | --- | --- | --- |
| POST /auth/session | Public | `{username,password}` | 200 `{principal_id,roles,active_org_id?,csrf_token}`; sets staff cookie. |
| POST /auth/logout | Staff or C | Empty | 204; revokes current session and clears cookie. |
| GET /auth/me | Staff or C | — | 200 `{principal_id,roles,active_org_id?,complaint_id?,csrf_token}`. |
| POST /complaint-intake-sessions | Public | Empty | 201 `{csrf_token,expires_at}`; sets temporary intake cookie. |
| POST /complaints | C intake | `ComplaintInput` below | 201 `Receipt + {complaint_id,receipt_secret}`. |
| POST /complaint-receipt-sessions | Public with receipt secret | `{complaint_id,receipt_secret}` | 200 `{complaint_id,expires_at,csrf_token}`; sets complaint-scoped cookie. |
| GET /complaints/{id} | C receipt | — | 200 `{id,status,received_at,last_updated_at,followup_open_count}`. |
| GET /complaints/{id}/follow-ups | C receipt or I | — | 200 `Page<FollowUp>`. |
| POST /complaints/{id}/follow-ups | I | `{investigation_id,prompt}` | 201 `FollowUp`. Complaint must be linked to the investigation. |
| POST /complaints/{id}/follow-ups/{question_id}/responses | C receipt | `{answer}` | 201 `{id,question_id,received_at}`. |
| GET /advisories | Public | `locality?,active?` | 200 `Page<Advisory>`; published verified projection only. |
| POST /advisories | P advisory grant | `{title,summary,source_url,locality?,valid_from,valid_to?}` | 201 draft `Advisory`. |
| GET /advisories/{id}/review | P advisory grant | — | 200 `Advisory` with ETag, including drafts. |
| POST /advisories/{id}/publication | P advisory grant | `{decision:"publish"\|"withdraw",reason}` with ETag | 200 `Advisory`. |
| GET /organizations | A or scoped staff | `type?` | 200 `Page<{id,name,type}>`; membership-limited for non-admins. |
| POST /organizations | A | `{name,type:"restaurant"\|"supplier"\|"hospital"\|"laboratory"\|"sandbox"}` | 201 `{id,name,type}`. |
| PUT /organizations/{id}/memberships/{principal_id} | A | `{role,enabled}` | 200 `{org_id,principal_id,role,enabled}`. |
| PUT /investigations/{id}/assignments/{principal_id} | A | `{grant:"investigate"\|"review",enabled}` | 200 `{investigation_id,principal_id,grant,enabled}`. |
| GET /jobs/{job_id} | Initiator with current scope or authorized resource reader | — | 200 `Job`. |

Staff accounts and global grants are seeded or provisioned through an audited admin process. The API membership route accepts only roles applicable to the organization. Assignment route grants have explicit server-side restrictions on eligible platform accounts.

```text
ComplaintInput = {symptoms:string[]|null,onset:ApproxTime,
                  exposures:Exposure[],others_ill:"yes"|"no"|"unknown",
                  additional_info?:string,device_hint?:DeviceHint}
FollowUp = {id:id,complaint_id:id,prompt:string,state:"open"|"answered",
            created_at:instant,answered_at?:instant}
Advisory = {id:id,title:string,summary:string,source_url:string,locality?:string,
            valid_from:instant,valid_to?:instant,status:"draft"|"published"|"withdrawn"}
```

Use one unknown exposure entry if the reporter cannot identify any food or venue. Keep distinct intake and receipt cookie scopes and explicit session expiry. A short-lived encrypted replay copy of the initial receipt allows retry after a lost acknowledgement within the same intake session and key; normal complaint requests never return the secret. A client stores the receipt for status access. The server stores only a verification digest after the replay window.

## Restaurant and supplier records

Registry operations below use the same four resource routes for each concrete collection. `{collection}` denotes a documentation placeholder, not a dynamic public router. Each request authorizes both the organization and the requested record, then separately validates linked records. A contributor picks another organization's canonical reference only through a limited lookup projection. A delivery recipient can view deliveries addressed to its branches.

| Route template | Auth | Request | Success |
| --- | --- | --- | --- |
| GET /organizations/{org_id}/{collection} | R/S own collection or I with relevant assignment | `effective_at?`, `verification_status?` where applicable | 200 `Page<Revision<T>>`. |
| POST /organizations/{org_id}/{collection} | R/S owner | `RevisionInput<T>` | 201 `Revision<T>`. |
| GET /organizations/{org_id}/{collection}/{id} | R/S scope or I with relevant assignment | `revision?` or `effective_at?` | 200 `Revision<T>` with ETag. |
| GET /organizations/{org_id}/{collection}/{id}/revisions | R/S scope or I with relevant assignment | `effective_from?,effective_to?` | 200 `Page<Revision<T>>`. |
| POST /organizations/{org_id}/{collection}/{id}/revisions | R/S owner | `RevisionInput<T>` with required reason and ETag | 201 `Revision<T>`. |
| GET /registry/references | R/S | `type:"branch"\|"supplier"\|"ingredient",q` | 200 `Page<{id,label,locality?}>`. |
| GET /organizations/{org_id}/incoming-deliveries | R own branches | `branch_id?,since?,until?` | 200 `Page<Revision<Delivery>>`. |
| GET /organizations/{org_id}/verification-tasks | R/S scope or I with scoped triage | `state?,due_before?` | 200 `Page<VerificationTask>`. |
| GET /organizations/{org_id}/verification-tasks/{id} | R/S scope or I with scoped triage | — | 200 `VerificationTask` with ETag. |
| POST /organizations/{org_id}/verification-tasks/{id}/decisions | I with scoped triage | `{decision:"verified"\|"needs_update",reason,next_review_at}` with ETag | 201 `VerificationTask`. |

For `GET .../{id}` use either revision or effective time. Effective time selects the record as currently known. Historical analyses use pinned snapshot revisions. Status and organization ownership are server-managed. A scheduled verifier generates due tasks keyed by target and due date. Recipe, supplier link, purchase and delivery revisions append auditable changes without replacing historical versions.

| Collection and owner | Data shape T |
| --- | --- |
| `restaurant-profiles` R, singleton | `{name,address,location:Place}`; organization links to the single profile. |
| `branches` R | `{name,address,location:Place}`. |
| `practice-records` R | `{branch_id,kind:"hygiene"\|"sanitation"\|"cleanliness"\|"preparation"\|"storage",description,observed_at}`. |
| `inspections` R | `{branch_id,inspected_at,summary,source_reference?}`. |
| `menu-items` R | `{branch_id,name,description?}`. |
| `recipes` R | `{menu_item_id,ingredients:[{ingredient_id,quantity?,unit?}]}`. |
| `supplier-links` R | `{branch_id,ingredient_id,supplier_id}`. |
| `purchases` R | `{branch_id,ingredient_id,supplier_id,purchased_at,quantity,unit,batch_id?:id\|null}`. |
| `supplier-profiles` S, singleton | `{name,address,location:Place}`. |
| `products` S | `{name,ingredient_ids:id[]}`. |
| `batches` S | `{product_id,batch_label,origin:Place,origin_ref?}`. |
| `deliveries` S | `Delivery = {recipient_branch_id,product_id,delivery_at,quantity,unit,batch_id:id\|null,purchase_ref?:id}`. |

Each singleton allows one identity per organization. Quantities are positive decimal strings with normalized unit codes. A null batch is explicitly unknown. Verification tasks read as `{id,target_type,target_id,state,due_at,next_review_at?,decided_by?,reason?}`. Ingredient reference data is versioned, seeded and curated under the catalog/admin process. Delivery reconciliation uses an authorized reference or a reviewed match.

## Professional evidence and data integrity

| Route | Auth | Request | Success |
| --- | --- | --- | --- |
| POST /hospital-submissions | H | `StructuredSubmission<HospitalFields>` or multipart `file` and JSON `metadata` part | 202 `Accepted + {receipt:Receipt}`. |
| POST /laboratory-submissions | L | `StructuredSubmission<LabFields>` or same multipart contract | 202 `Accepted + {receipt:Receipt}`. |
| POST /sandbox/hospital-submissions | M | `StructuredSubmission<HospitalFields>` with facility-unique `external_submission_id` | 202 same acknowledgement. Replay by external ID and matching body returns prior receipt. |
| GET /submissions | H/L own or I assigned/scoped triage | `kind?,status?,received_from?,received_to?` | 200 `Page<SubmissionView>`. |
| GET /submissions/{id} | H/L own or I assigned/scoped triage | — | 200 `SubmissionView`. |
| GET /evidence-requests | H/L recipient or I assigned | `investigation_id?,state?` | 200 `Page<EvidenceRequest>`. |
| POST /investigations/{id}/evidence-requests | I | `{recipient_org_id,prompt,due_at?}` | 201 `EvidenceRequest`. |
| POST /evidence-requests/{id}/responses | H/L addressed organization | `{submission_id,message?}` | 201 `{id,request_id,submission_id,received_at}`. |
| GET /evidence | I assigned/scoped triage | `investigation_id?,linked_record_id?,source_type?,since?,until?,flag?` | 200 `Page<EvidenceVersion>`. |
| GET /evidence/{id}/versions | I assigned/scoped triage | — | 200 `Page<EvidenceVersion>`. |
| GET /evidence/{id}/versions/{version} | I assigned, P with scoped source grant | — | 200 `EvidenceVersion` with ETag. |
| POST /evidence/{id}/versions | I with reviewed correction authority | `{corrected_fields,reason}` with ETag | 201 `EvidenceVersion`. |
| GET /submissions/{id}/original | I with source grant or H/L own accepted clean source | — | 200 authorized attachment in its validated media type. |
| GET /resolution-tasks | I scoped triage | `type?,state?,investigation_id?` | 200 `Page<ResolutionTask>`. |
| GET /resolution-tasks/{id} | I scoped triage | — | 200 `ResolutionTask` with ETag. |
| POST /resolution-tasks/{id}/decisions | I scoped triage | `{decision:"link"\|"merge"\|"separate"\|"accept"\|"retain_conflict"\|"defer",target_id?,reason}` with ETag | 201 `{task_id,decision,affected_ids,decided_at}`. |

```text
Metadata = {external_submission_id?:string,investigation_id?:id,
            evidence_request_id?:id,declared_format?:"pdf"|"text"}
StructuredSubmission<T> = {metadata:Metadata,fields:T}
HospitalFields = {symptoms:string[]|null,suspected_diagnosis?:string,
                  onset:ApproxTime,test_results:ReportedTest[],exposures:Exposure[],
                  relevant_dates:[{label:string,when:ApproxTime}]}
ReportedTest = {label:string,result?:string,performed_at?:ApproxTime}
LabFields = {sample_id:string|null,sample_type:"food"|"clinical"|"water"|"environmental",
             sample_origin?:string,collected:ApproxTime,method?:string,
             organism?:string,result:"positive"|"negative"|"inconclusive"|"pending",
             batch_id?:id,batch_label?:string}
SubmissionView = {id:id,kind:string,status:string,received_at:instant,
                  source_type:"structured"|"document"|"feedback",flags:string[],
                  evidence_ids?:id[]}
EvidenceVersion = {id:id,version:int,submission_id:id,recorded_at:instant,
                   fields:[{path:string,raw:json,normalized:json,provenance:ProvenanceRef}],
                   flags:[{code:string,field_path?:string}],review_state:string}
EvidenceRequest = {id:id,investigation_id:id,recipient_org_id:id,prompt:string,
                   due_at?:instant,state:"open"|"responded"|"closed"}
ResolutionTask = {id:id,type:"entity_match"|"duplicate"|"contradiction"|"extraction",
                  state:string,candidate_ids:id[],evidence_refs:ProvenanceRef[],flags:string[]}
```

Missing or uncertain case facts remain representable. Reject malformed transport, unauthorized references and invalid typed inputs; persist plausible but contradictory facts with a flag and human review. An org learns only its own submission and receipt projection. Evidence linking and merge operations authorize every affected record, not just the task.

For example, a sandbox hospital submits a synthetic report with unknown onset and a source-assigned replay ID:

```json
{
  "metadata": {"external_submission_id": "synthetic-hospital-004"},
  "fields": {
    "symptoms": ["nausea"],
    "onset": {"precision": "unknown"},
    "test_results": [],
    "exposures": [],
    "relevant_dates": []
  }
}
```

A successful intake returns `202` with the submission as `resource_id`, `status:"queued"`, a receipt in `received` state and a job URL. Acceptance and evidence linkage happen after validation.

## Catalog and investigations

All investigation resources are read through assignment or the explicitly defined review scope.

| Route | Auth | Request | Success |
| --- | --- | --- | --- |
| GET /knowledge/search | I/P | `q,agent?,topic?,catalog_version?` | 200 `Page<KnowledgeHit>`; published releases. |
| POST /knowledge/releases | P catalog grant | `{source_manifest_id,notes}` | 202 `Accepted` for indexing a reviewed source manifest. |
| GET /knowledge/releases/{id} | I/P | — | 200 `{id,version,state,source_manifest_id,published_at?}`. |
| GET /analysis-configurations | I/P | `ranking_mode?` | 200 `Page<{id,version,ranking_mode,study_designs:string[],summary}>` of reviewed, enabled configurations. |
| GET /investigations | I/P | `state?` | 200 `Page<Investigation>`. |
| POST /investigations | I with creation grant | `{title,case_definition,scope_summary}` | 201 `Investigation` with creator assigned. |
| GET /investigations/{id} | I/P | — | 200 `Investigation` with ETag. |
| POST /investigations/{id}/evidence-links | I | `{evidence_version_id,reason}` with investigation ETag | 201 `{link_id,evidence_revision,reanalysis_job_id?}`. |
| GET /investigations/{id}/snapshots/{snapshot_id} | I/P | — | 200 `SnapshotSummary`. |
| POST /investigations/{id}/traces | I | `{snapshot_id,seed_type,seed_id,direction,max_depth?,max_nodes?,max_edges?}` | 202 `Accepted`. |
| GET /investigations/{id}/traces/{trace_id} | I/P | — | 200 `Trace`. |
| POST /investigations/{id}/runs | I | `{catalog_version,config_id,ranking_mode:"ordinal"\|"bayesian",study_design?}` with investigation ETag | 202 `Accepted`; freezes a new snapshot. |
| GET /investigations/{id}/runs | I/P | `state?` | 200 `Page<Run>`. |
| GET /investigations/{id}/runs/{run_id} | I/P | — | 200 `Run`. |
| POST /investigations/{id}/external-determinations | P | `{attributed_to,determined_at,source_reference,evidence_version_id,finding_key,rationale}` | 201 `{id,investigation_id,finding_key,recorded_at}`. |

```text
KnowledgeHit = {entry_id:id,catalog_version:string,source_url:string,
                source_snapshot_date:string,topic:string,agent?:string,excerpt:string}
Investigation = {id:id,title:string,state:string,case_definition:string,
                 scope_summary:string,evidence_revision:int,current_run_id?:id}
SnapshotSummary = {id:id,evidence_revision:int,created_at:instant,catalog_version:string,
                   config_id:id,manifest_version:string}
Trace = {id:id,snapshot_id:id,nodes:[{id:id,type:string,label:string}],
         edges:[{id:id,from_id:id,to_id:id,type:string,evidence_refs:ProvenanceRef[]}],
         paths:[{edge_ids:id[],status:"documented"|"candidate"}],
         gaps:string[],truncated:boolean}
Run = {id:id,snapshot_id:id,state:string,current:boolean,
       result?:{clusters:Cluster[],statistics:Statistic[],hypotheses:Hypothesis[],
                recommendations:Recommendation[],outcome:"ranked"|"insufficient_evidence",
                comparison?:{predecessor_report_id:id,added_evidence_ids:id[],rank_changes:string[]}}}
Cluster = {id:id,case_count:int,member_case_ids:id[],membership_rule:string,
           missing_location_count:int,time_bucket_counts:json,coarse_area_counts:json}
Statistic = {key:string,value:number|null,denominator?:int,missing_count:int,
             interval?:{lower:number,upper:number,method:string},suppression_reason?:string}
Hypothesis = {id:id,label:string,rank:int|null,rationale:string,uncertainty:string,
              support:ProvenanceRef[],contradictions:ProvenanceRef[],gaps:string[],
              posterior?:number,model_version?:string}
Recommendation = {id:id,objective:string,hypothesis_ids:id[],evidence_gap:string,
                  feasibility:string,priority:int,rationale:string}
```

Trace seeds are `exposure|branch|delivery|batch`, direction is `forward|backward|both`. Bound the requested graph size and enforce server-side hard caps. Optional `study_design` is `{design:"cohort"|"case_control",definition_id:id}`. The definition must be an enabled versioned configuration with eligibility, case definition and grouping fields. Run summaries return scoped projections of case and evidence references. Only a validated advanced model can expose `posterior`.

## Reports, simulated delivery and feedback

| Route | Auth | Request | Success |
| --- | --- | --- | --- |
| POST /investigations/{id}/reports | I | `{run_id,predecessor_report_id?,summary_notes?}` | 201 `ReportVersion` draft. |
| GET /investigations/{id}/reports | I/P | `state?` | 200 `Page<ReportVersion>`. |
| GET /reports/{report_id} | I/P | — | 200 `ReportVersion` with ETag. |
| POST /reports/{report_id}/review | P | `{decision:"approve"\|"return",reason}` with ETag | 202 `Accepted` for approval and export work; 200 `ReportVersion` for return. |
| GET /reports/{report_id}/exports/{format} | I/P or G through assigned delivered version | `format=pdf\|json` path value | 200 attachment, `application/pdf` or `application/json`. |
| POST /reports/{report_id}/deliveries | P | `{simulated_recipient_id}` | 202 `Accepted` or 200 existing `DeliveryView`. Version must be approved with ready artifacts. |
| GET /deliveries/{id} | I/P or G assigned delivery | — | 200 `DeliveryView`. |
| GET /sandbox/inbox | G | `state?` | 200 `Page<DeliveryView>`. |
| POST /sandbox/inbox/{delivery_id}/feedback | G assigned delivery | `{type:"inspection"\|"sampling",observed_at,summary,reference_code?}` | 202 `Accepted`; queues validation and platform linkage review. |
| GET /investigations/{id}/feedback | I/P | `state?` | 200 `Page<{id,delivery_id?,submission_id,state,evidence_version_id?}>`. |

G downloads the redacted version through the delivery relationship. G never receives evidence originals, clinical details or investigator-only routes. Simulated feedback creates a normal provenance record tagged `simulated`; it cannot establish an external determination. An assigned investigator uses the evidence-links route to accept feedback or new lab evidence. Acceptance after a released version enqueues a reassessment, which creates one successor draft with a comparison to that released predecessor.

```text
ReportVersion = {id:id,investigation_id:id,version:int,run_id:id,
                 predecessor_report_id?:id,state:"draft"|"returned"|"approved",
                 artifacts_state:"pending"|"ready"|"failed"|null,
                 approved_at?:instant,artifact_links?:{pdf:string,json:string}}
ReportExport = {schema_version:string,report_id:id,investigation_id:id,version:int,
                prototype_label:string,summary:string,case_definition:string,
                counts:{distinct_cases:int,unknown_onset:int,unknown_area:int},
                symptom_counts:Bucket[],time_distribution:Bucket[],area_distribution:Bucket[],
                possible_agents:string[],suspected_foods:string[],suspected_ingredients:string[],
                linked_entities:[{kind:"restaurant"|"supplier",label:string,evidence_alias_ids:id[]}],
                batch_references:string[],hypotheses:ReportHypothesis[],evidence_aliases:EvidenceAlias[],
                findings:[{label:"suspected"|"supported"|"externally_confirmed",
                           summary:string,evidence_alias_ids:id[]}],
                uncertainty:string[],missing_information:string[],recommendations:Recommendation[],
                predecessor_report_id?:id,approved_at:instant}
Bucket = {label:string,count:int|null,suppressed:boolean}
EvidenceAlias = {id:id,source_kind:string,version:int,description:string}
ReportHypothesis = {id:id,label:string,rank:int|null,rationale:string,uncertainty:string,
                    support_alias_ids:id[],contradiction_alias_ids:id[],gaps:string[],
                    posterior?:number,model_version?:string}
DeliveryView = {id:id,report_id:id,report_version:int,state:"queued"|"delivered"|"failed",
                simulated:true,recipient_label:string,receipt_id?:id,delivered_at?:instant}
```

`ReportExport` uses redacted evidence aliases without raw locators. A suppressed bucket has a null count and `suppressed:true`. Both renderers use the same audience-specific snapshot and version.

## Errors and state rules

```json
{
  "type": "urn:trace-bite:problem:validation",
  "title": "Submitted fields did not pass validation",
  "status": 422,
  "code": "validation_failed",
  "request_id": "example-request",
  "errors": [
    {"pointer": "/exposures/0/consumed/end", "code": "invalid_interval"}
  ]
}
```

| HTTP | Usage |
| --- | --- |
| 400 | Invalid or duplicated query parameter, invalid cursor, missing idempotency key, malformed JSON or multipart envelope. |
| 401 | Missing, expired or invalid credential; include applicable authentication challenge. |
| 403 | Authenticated caller lacks the route grant or fails a browser write security check. |
| 404 | Resource absent or outside object scope, including wrong parent path. |
| 409 | Idempotency conflict, prohibited state transition, duplicate active link or draft/unready report delivery. |
| 412 / 428 | Stale or missing required version precondition. |
| 413 / 415 | Upload or request too large, or media type outside the accepted contract. |
| 422 | A submitted field or combination fails schema or domain validation. Report bounded safe error details without echoing raw values. |
| 429 / 503 | Rate limit or temporary unavailability. Provide `Retry-After` when appropriate. |
| 500 | Unexpected error. Return a request ID and generic text. |

Submission phases are `received → processing → needs_review → accepted`, with rejection and irrecoverable failure terminal states. Structured evidence may pass automatic checks without manual field corrections. Evidence linking for investigation remains authorized. Job retry changes job state within the same resource identity. Approved report content, published deliverables and receipts are immutable. A returned draft is revised through a successor version. Repeated delivery to the same simulated recipient returns the prior delivery identity and receipt.

`GET /health/live` and `GET /health/ready` are internal infrastructure probes. They return a minimal status and readiness may return 503. They do not reveal dependency topology or evidence information.
