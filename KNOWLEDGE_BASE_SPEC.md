# Scientific knowledge base

Foodborne Outbreak Investigator · Catalog release `2026.12.23-1`

The catalog supports investigation-level compatibility and source review. It covers 14 clinical profiles from 18 references across bacterial infections, bacterial intoxications, viral and parasitic illness, and selected seafood-related non-infectious hazards. This release separates emetic and diarrhoeal presentations of *Bacillus cereus* and intestinal and invasive listeriosis.

## Knowledge layers

| Layer | Files and contents |
| --- | --- |
| Structured profiles | [profiles.json](scientific_knowledge/profiles.json) holds non-exclusive food associations, symptoms, syndrome-specific onset intervals, prevention context, laboratory interpretation, limitations and alternative explanations. Each factual block identifies its source. |
| Searchable documents | [documents.json](scientific_knowledge/documents.json) contains project-authored summaries, with source IDs per section. Section text and profile notes are split into bounded chunks with a stable ID, topic, title and source metadata. |
| Source provenance | [sources.json](scientific_knowledge/sources.json) holds publisher, title, URL, displayed publication or review date, retrieval date, reuse and scope. Dates absent from the cited page remain null. [Source registry](SOURCE_REGISTRY.md) records review decisions. |

Timing entries retain the reported basis and any missing bound. Typical ranges, typical points, wider observed ranges and open-ended or qualitative descriptions have separate types. The service returns every cited comparison that applies. A case interval outside a typical window remains distinguishable from the wider reference interval. The catalog records the different framing between CDC's consumer and outbreak references for salmonellosis and listeriosis. Validation rejects missing source IDs and incoherent bounds, and reports differences among same-basis ranges. Food categories are examples rather than exclusion rules.

The catalog provides prevention and evidence-interpretation context. Verified laboratory observations remain linked to their submitted sample and clinical context. Corroboration requires investigator review of epidemiology, traceback and other findings. [CDC investigation steps](https://www.cdc.gov/foodborne-outbreaks/outbreak-basics/investigation-steps.html)

## Local retrieval and ingestion

The loader validates release versions, citation links and intervals before building the in-memory index. The default ranker combines deterministic TF–IDF term matching, controlled vocabulary normalization and local latent semantic analysis using NumPy singular value decomposition. Documents and queries are projected into the same vector space and compared by cosine similarity. The keyword fallback shares the vocabulary and citation behavior. Neither path needs an external embedding service or LLM.

The export command writes the versioned manifest, chunk metadata, vocabulary, projection and embeddings. The API builds its in-memory index directly from the installed release. This process reads only the scientific catalog files. Case evidence and evaluator keys are separate inputs, and the corpus directory does not hold them. Search results describe relevance and timing compatibility. Statistical ranking and the supported/contradictory evidence assessment belong to the investigation engine.

From the repository root, after the editable install in [Application setup](APPLICATION_SETUP.md), run:

```powershell
.\.venv\Scripts\python -m trace_bite.knowledge validate
.\.venv\Scripts\python -m trace_bite.knowledge build .private/scientific-index.json
.\.venv\Scripts\python -m trace_bite.knowledge search "norovirus vomiting leafy vegetables"
.\.venv\Scripts\python -m trace_bite.knowledge --keyword search "water and giardiasis"
```

In the investigator workspace, open **Scientific references**. The authenticated API supports `GET /api/v1/knowledge/search?q=...`, `GET /api/v1/knowledge/profiles` and `GET /api/v1/knowledge/profiles/{profile_id}`. For structured retrieval, call `POST /api/v1/knowledge/search` with the staff session and CSRF header:

```json
{
  "symptoms": ["vomiting", "diarrhoea"],
  "foods": ["leafy vegetables"],
  "onset": {"lower_hours": 18, "upper_hours": 30},
  "laboratory": ["reported norovirus result"],
  "mechanisms": ["water exposure"],
  "limit": 8
}
```

The service returns cited passages and the release ID. Use generic descriptors in queries and keep case identifiers and narrative details in the evidence system.

## Review and release workflow

1. Inspect the original source and record what it supports and which jurisdiction, syndrome or population it describes.
2. Add a project-authored synopsis and cite the source. Normalize time units to hours while preserving the source's scope. For conflicting or differently framed ranges, retain both citations and record the reason.
3. Run catalog validation and the evidence-independent retrieval tests. Review the highest-ranked hits for their relevance and source coverage.
4. Advance the corpus version across the three files and retain the earlier Git release for reproducibility. Store the version with investigation runs once the engine consumes this service.
