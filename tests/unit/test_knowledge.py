import json
from pathlib import Path

import pytest

from trace_bite.knowledge import Corpus, Retriever, get_retriever, validate_window

DATA = Path(__file__).resolve().parents[2] / "scientific_knowledge"


def test_reference_catalog_has_coverage_and_versioned_citations():
    corpus = Corpus(DATA)
    assert len(corpus.profiles) == 14
    assert len(corpus.sources) == 18
    assert len(corpus.chunks) > 90
    for profile_id in corpus.profiles:
        view = corpus.profile_view(profile_id)
        assert view["corpus_version"] == corpus.version
        assert view["citations"]
        assert all(source["url"].startswith("https://") and source["retrieved_on"] for source in view["citations"])
    assert corpus.profile_view("listeria-intestinal")["timing_variation"]["review_notes"]


def test_semantic_and_keyword_queries_include_source_evidence():
    retrieval = get_retriever(DATA)
    for prepared in (retrieval, get_retriever(DATA, keyword_only=True)):
        result = prepared.search(query="norovirus emesis leafy vegetables", limit=6)
        assert "norovirus" in {row["profile_id"] for row in result["items"]}
        assert all(row["sources"] for row in result["items"])
        assert all("probability" not in row for row in result["items"])
        assert prepared.search(query="qzxqvob")["items"] == []
    assert get_retriever(DATA, keyword_only=True).result([])["mode"] == "keyword"


def test_reference_intervals_keep_unknown_bound_and_disagreement():
    retrieval = get_retriever(DATA)
    onset = retrieval.corpus.profile_view("salmonella-nontyphoidal", onset=(120, 130))
    diagnostics = {row["kind"]: row["compatibility"] for row in onset["interval_comparison"]}
    assert diagnostics["typical"] == "outside_reference_interval"
    assert diagnostics["reported_range"] == "overlap"
    assert onset["timing_variation"]["review_notes"]
    histamine = retrieval.corpus.profile_view("seafood-histamine", onset=(2, 4))
    assert histamine["interval_comparison"][0]["compatibility"] == "qualitative_reference_only"
    assert histamine["interval_comparison"][0]["max_hours"] is None


def test_index_structure_has_no_incident_or_evaluator_input():
    corpus = Corpus(DATA)
    keywords = Retriever(corpus, keyword_only=True).indexed_manifest()
    assert keywords["embeddings"] is None
    payload = json.dumps(keywords)
    assert "synthetic-v1" not in payload and "expected_behavior" not in payload
    if get_retriever(DATA).result([])["mode"] == "local_lsa":
        vectors = get_retriever(DATA).indexed_manifest()
        assert len(vectors["embeddings"]) == len(corpus.chunks)
        assert len(vectors["projection"]) == len(vectors["vocabulary"])


def test_corpus_rejects_unsourced_or_reversed_ranges():
    corpus = Corpus(DATA)
    with pytest.raises(ValueError):
        validate_window({"source":"cdc-symptoms","kind":"typical","min_hours":10,"max_hours":1},corpus.sources)
    with pytest.raises(ValueError):
        validate_window({"source":"unverified","kind":"typical","min_hours":1,"max_hours":2},corpus.sources)
