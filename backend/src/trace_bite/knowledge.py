"""Read and query the versioned scientific corpus without incident or evaluator input."""

import argparse
import json
import math
import os
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

try:
    import numpy as np
except ImportError:  # Local keyword fallback for a minimal install.
    np = None

SECTIONS = ("symptoms", "food_associations", "prevention_context", "laboratory_context", "limitations", "source_comparability")
INTERVALS = {"typical", "typical_point", "usual_upper_bound", "reported_lower_bound", "reported_range", "consumer_summary", "descriptive"}
NORMAL_TERMS = {
    "diarrhea": "diarrhoea", "emesis": "vomiting", "vomit": "vomiting", "stomach": "abdominal",
    "belly": "abdominal", "cramping": "cramps", "cramp": "cramps",
    "uncooked": "raw", "chicken": "poultry", "cheeses": "cheese", "unpasteurized": "unpasteurised",
    "pasteurization": "pasteurisation", "traceability": "traceback", "groceries": "food",
    "gastrointestinal": "enteric", "illnesses": "illness", "clostridial": "clostridium",
}
WORDS = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
STOP_WORDS = frozenset("a about an and are as at be by can for from in into is it its of on or only the to with".split())


@dataclass(frozen=True)
class Chunk:
    id: str
    title: str
    topic: str
    profile_id: str | None
    text: str
    source_ids: tuple[str, ...]


def terms(text):
    value = text.casefold().replace("loose stools", "diarrhoea").replace("food poisoning", "foodborne illness")
    return [NORMAL_TERMS.get(word, word) for word in WORDS.findall(value) if word not in STOP_WORDS]


def sentence_blocks(text, max_words=90):
    words = text.split()
    for offset in range(0, len(words), max_words):
        yield " ".join(words[offset:offset + max_words])


def load_json(root, name):
    return json.loads((root / name).read_text(encoding="utf-8"))


def add_chunks(destination, key, title, topic, profile_id, text, citations):
    for number, paragraph in enumerate(sentence_blocks(text), start=1):
        destination.append(Chunk(f"{key}.{number}", title, topic, profile_id, paragraph, tuple(dict.fromkeys(citations))))


def validate_reference(source_id, sources):
    if source_id not in sources:
        raise ValueError(f"Unknown scientific source: {source_id}")


def validate_window(window, sources):
    validate_reference(window["source"], sources)
    low, high = window["min_hours"], window["max_hours"]
    if window["kind"] == "descriptive" and low is None and high is None:
        return
    if window["kind"] not in INTERVALS or (low is None and high is None):
        raise ValueError(f"An interval needs a stated basis and at least one bound: {window}")
    for bound in (low, high):
        if bound is not None and (type(bound) not in {int, float} or not math.isfinite(bound) or bound < 0):
            raise ValueError(f"Invalid onset bound: {bound}")
    if low is not None and high is not None and high < low:
        raise ValueError(f"Reversed onset bounds: {window}")
    if window["kind"] == "usual_upper_bound" and (low is not None or high is None):
        raise ValueError("The reference only provides an upper bound.")
    if window["kind"] == "reported_lower_bound" and (low is None or high is not None):
        raise ValueError("The reference only provides a lower bound.")
    if window["kind"] == "typical_point" and (low is None or low != high):
        raise ValueError("A typical point has one value.")


class Corpus:
    def __init__(self, root):
        catalog = load_json(root, "sources.json")
        clinical = load_json(root, "profiles.json")
        documents = load_json(root, "documents.json")
        self.version = catalog["corpus_version"]
        if {self.version, clinical["corpus_version"], documents["corpus_version"]} != {self.version}:
            raise ValueError("Catalog components have inconsistent release versions.")
        self.sources = {}
        for source in catalog["sources"]:
            parsed = urlsplit(source["url"])
            if source["id"] in self.sources or parsed.scheme != "https" or not parsed.hostname or parsed.username:
                raise ValueError(f"Invalid or repeated source {source['id']}")
            date.fromisoformat(source["retrieved_on"])
            published = source["published_on"]
            if published:
                date.fromisoformat(published + {4: "-01-01", 7: "-01"}.get(len(published), ""))
            self.sources[source["id"]] = source
        self.profiles = {}
        chunks = []
        for profile in clinical["profiles"]:
            key, title = profile["id"], profile["name"]
            if key in self.profiles:
                raise ValueError(f"Repeated hazard ID: {key}")
            self.profiles[key] = profile
            for section in SECTIONS:
                if section not in profile or (not profile[section] and section != "source_comparability"):
                    raise ValueError(f"Incomplete profile: {key} / {section}")
                for number, item in enumerate(profile[section], start=1):
                    validate_reference(item["source"], self.sources)
                    body = ", ".join(item["terms"]) if "terms" in item else item["text"]
                    label = section.replace("_", " ")
                    add_chunks(chunks, f"{key}.{section}.{number}", title, section, key,
                               f"{title}. {label.capitalize()}: {body}", (item["source"],))
            for number, interval in enumerate(profile["incubation"], start=1):
                validate_window(interval, self.sources)
                add_chunks(chunks, f"{key}.timing.{number}", title, "incubation", key,
                           f"{title}. Exposure-to-onset timing. {interval['context']}", (interval["source"],))
        for document in documents["documents"]:
            for number, section in enumerate(document["sections"], start=1):
                if not section["sources"]:
                    raise ValueError(f"Document section missing citations: {document['id']}")
                for reference in section["sources"]:
                    validate_reference(reference, self.sources)
                add_chunks(chunks, f"{document['id']}.{number}", document["title"], section["title"],
                           None, section["text"], section["sources"])
        if len({chunk.id for chunk in chunks}) != len(chunks):
            raise ValueError("Corpus chunk IDs must be unique.")
        self.chunks = tuple(chunks)

    def cite(self, ids):
        return [self.sources[key] for key in dict.fromkeys(ids)]

    def profile_view(self, profile_id, *, onset=None):
        profile = self.profiles[profile_id]
        windows = profile["incubation"]
        reasons = []
        if onset is not None:
            lower, upper = onset
            for window in windows:
                low, high = window["min_hours"], window["max_hours"]
                overlap = not ((low is not None and upper < low) or (high is not None and lower > high))
                if window["kind"] == "descriptive":
                    status = "qualitative_reference_only"
                elif low is None or high is None:
                    status = "within_open_bound" if overlap else "outside_reference_bound"
                else:
                    status = "overlap" if overlap else "outside_reference_interval"
                reasons.append({**window, "compatibility": status})
        references = [item["source"] for section in (*SECTIONS, "incubation") for item in profile[section]]
        return {**profile, "corpus_version": self.version, "citations": self.cite(references),
                "interval_comparison": reasons, "timing_variation": timing_variation(profile)}


def timing_variation(profile):
    comparable = defaultdict(set)
    for interval in profile["incubation"]:
        comparable[interval["kind"]].add((interval["min_hours"], interval["max_hours"]))
    differing = [kind for kind, intervals in comparable.items() if len(intervals) > 1]
    return {"different_same_basis_ranges": differing, "review_notes": profile["source_comparability"]}


class Retriever:
    def __init__(self, corpus, *, keyword_only=False):
        self.corpus = corpus
        self.counts = [Counter(self.chunk_terms(chunk)) for chunk in corpus.chunks]
        frequencies = Counter(token for document in self.counts for token in document)
        self.vocabulary = {name: position for position, name in enumerate(sorted(frequencies))}
        self.weights = {word: math.log((1 + len(self.counts)) / (1 + count)) + 1 for word, count in frequencies.items()}
        self.basis = self.vectors = None
        if np is not None and not keyword_only and self.vocabulary:
            matrix = np.stack([self.vector(counts) for counts in self.counts])
            _, _, right = np.linalg.svd(matrix, full_matrices=False)
            self.basis = right[:min(24, len(right))].T
            dense = matrix @ self.basis
            self.vectors = dense / np.maximum(np.linalg.norm(dense, axis=1, keepdims=True), 1e-12)

    def chunk_terms(self, chunk):
        aliases = self.corpus.profiles[chunk.profile_id]["aliases"] if chunk.profile_id else ()
        return terms(" ".join([chunk.text, chunk.topic, " ".join(aliases)]))

    def vector(self, counts):
        vector = np.zeros(len(self.vocabulary))
        for term, count in counts.items():
            if term in self.vocabulary:
                vector[self.vocabulary[term]] = (1 + math.log(count)) * self.weights[term]
        return vector / max(float(np.linalg.norm(vector)), 1e-12)

    def indexed_manifest(self):
        return {
            "corpus_version": self.corpus.version,
            "mode": "local_lsa" if self.vectors is not None else "keyword",
            "sources": self.corpus.sources,
            "chunks": [asdict(chunk) for chunk in self.corpus.chunks],
            "vocabulary": self.vocabulary,
            "idf": self.weights,
            "embeddings": self.vectors.round(7).tolist() if self.vectors is not None else None,
            "projection": self.basis.round(7).tolist() if self.basis is not None else None,
        }

    def search(self, *, query="", symptoms=(), foods=(), laboratory=(), mechanisms=(), onset=None, agent=None, limit=10):
        if agent and agent not in self.corpus.profiles:
            raise ValueError("Unknown hazard profile.")
        observations = terms(" ".join((query, *symptoms, *foods, *laboratory, *mechanisms)))
        keyword = Counter(observations)
        if not keyword and onset is None and not agent:
            return self.result([])
        semantic = None
        if self.vectors is not None and keyword:
            projected = self.vector(keyword) @ self.basis
            magnitude = np.linalg.norm(projected)
            if magnitude:
                semantic = self.vectors @ (projected / magnitude)
        ranked = []
        views = {}
        for index, chunk in enumerate(self.corpus.chunks):
            if agent and chunk.profile_id != agent:
                continue
            profile_id = chunk.profile_id
            profile = self.corpus.profiles.get(profile_id)
            if profile_id and profile_id not in views:
                views[profile_id] = self.corpus.profile_view(profile_id, onset=onset)
            common = self.counts[index].keys() & keyword.keys()
            lex = sum(self.weights[word] * (1 + math.log(self.counts[index][word])) for word in common)
            overlap_terms = []
            if profile:
                for label, supplied, section in (("symptom", symptoms, "symptoms"), ("food", foods, "food_associations")):
                    overlap = set(terms(" ".join(supplied))) & set(terms(" ".join(
                        term for block in profile[section] for term in block["terms"])))
                    if overlap:
                        overlap_terms.extend(f"{label}:{item}" for item in sorted(overlap))
            compatibility = views[profile_id]["interval_comparison"] if profile_id else []
            overlap = any(item["compatibility"] in {"overlap", "within_open_bound"} for item in compatibility)
            if not (lex or agent or overlap_terms or (overlap and chunk.topic == "incubation")
                    or (semantic is not None and semantic[index] >= 0.29)):
                continue
            dense = float(max(0, semantic[index])) if semantic is not None else 0
            score = math.log1p(lex) + 0.7 * dense + 0.12 * len(overlap_terms)
            if overlap and chunk.topic == "incubation":
                score += 0.75
            ranked.append((score, chunk, sorted(common), overlap_terms, compatibility))
        ranked.sort(key=lambda row: (-row[0], row[1].id))
        hits = [
            {**asdict(chunk), "matched_terms": matched, "structured_matches": structured,
             "interval_comparison": comparison, "sources": self.corpus.cite(chunk.source_ids)}
            for _, chunk, matched, structured, comparison in ranked[:limit]
        ]
        return self.result(hits)

    def result(self, hits):
        return {"corpus_version": self.corpus.version, "mode": "local_lsa" if self.vectors is not None else "keyword",
                "interpretation": "Reference relevance only. Evaluate hypotheses separately using investigation evidence.",
                "items": hits}


@lru_cache(maxsize=4)
def get_retriever(path=None, keyword_only=False):
    root = Path(path or os.getenv("TRACE_BITE_SCIENTIFIC_CORPUS", "scientific_knowledge"))
    return Retriever(Corpus(root), keyword_only=keyword_only)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path)
    parser.add_argument("--keyword", action="store_true")
    command = parser.add_subparsers(dest="command", required=True)
    command.add_parser("validate")
    build = command.add_parser("build")
    build.add_argument("output", type=Path)
    search = command.add_parser("search")
    search.add_argument("query")
    search.add_argument("--agent")
    options = parser.parse_args()
    retrieval = get_retriever(options.corpus, options.keyword)
    if options.command == "validate":
        data = retrieval.corpus
        print(f"{data.version}: {len(data.sources)} references, {len(data.profiles)} profiles, {len(data.chunks)} chunks")
    elif options.command == "build":
        options.output.parent.mkdir(parents=True, exist_ok=True)
        options.output.write_text(json.dumps(retrieval.indexed_manifest(), separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"Wrote {options.output}")
    else:
        print(json.dumps(retrieval.search(query=options.query, agent=options.agent), indent=2))


if __name__ == "__main__":
    main()
