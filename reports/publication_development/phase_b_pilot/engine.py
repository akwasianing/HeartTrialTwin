"""Controlled retrieval arms and a shared deterministic, evidence-only renderer."""
from __future__ import annotations

from collections import defaultdict
import json
import re
import sqlite3
import sys
from time import perf_counter

from corpus import FEATURES, FIELD_LABEL, ROOT, SNAPSHOT, Atom, read_json, require

MAX_CANDIDATES = 8
MAX_RANKED = 128
MAX_EVIDENCE = 32
MAX_CHARACTERS = 16000
SEEDS = 8
MAX_EDGE_READS = 64
MAX_EXPANDED = 24
K_VALUES = (1, 5, 10, 32)
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
ARMS = ("structured", "sparse", "dense", "graph")
OUTCOME_NOTICE = "Registered planned outcomes are not observed clinical results."


class DenseUnavailable(RuntimeError):
    pass


def norm(value):
    return " ".join(value.casefold().split())


def rank_text(atom: Atom):
    # Same text in both lexical and dense representations. No gold data or IDs.
    return atom.text()[:512]


def usable(atom, request):
    dates = request["dates"]
    return (atom.date in dates and atom.field in request["fields"]
            and (not request["ids"] or atom.nct in request["ids"]))


class StudyEvidence:
    def __init__(self, atoms, membership):
        self.atoms, self.membership = atoms, membership
        self.by_nct = defaultdict(list)
        self.graph = defaultdict(list)
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
            CREATE TABLE atoms(key TEXT PRIMARY KEY, nct TEXT, field TEXT, day TEXT, value TEXT);
            CREATE INDEX atoms_scope ON atoms(day, field, nct);
            CREATE INDEX atoms_facets ON atoms(day, field, value, nct);
        """)
        rows = []
        for a in atoms.values():
            self.by_nct[a.nct].append(a)
            if a.relationship and a.date == SNAPSHOT:
                self.graph[a.nct].append(a)
            rows.append((a.key, a.nct, a.field, a.date, norm(a.values[0])))
        self.db.executemany("INSERT INTO atoms VALUES (?, ?, ?, ?, ?)", rows)
        self.db.execute("PRAGMA query_only=ON")

    def pool(self, request):
        ids = request["ids"]
        candidates = (a for n in ids for a in self.by_nct[n]) if ids else self.atoms.values()
        return [a for a in candidates if usable(a, request)]

    def structured(self, request):
        facets = sorted(request["facets"].items())
        fields = request["fields"]
        dates = request["dates"]
        params = [*fields, *dates]
        sql = f"SELECT a.key FROM atoms a WHERE a.field IN ({marks(fields)}) AND a.day IN ({marks(dates)})"
        if request["ids"]:
            sql += f" AND a.nct IN ({marks(request['ids'])})"
            params += request["ids"]
        for field, value in facets:
            sql += " AND EXISTS(SELECT 1 FROM atoms f WHERE f.nct=a.nct AND f.day=a.day AND f.field=? AND f.value=?)"
            params += [field, value]
            sql += " AND (a.field<>? OR a.value=?)"
            params += [field, value]
        sql += " ORDER BY a.nct,a.day,a.field,a.key LIMIT ?"
        return [(key, None) for key, in self.db.execute(sql, [*params, MAX_RANKED])]


def marks(items):
    require(bool(items), "Empty SQL parameter list")
    return ",".join(["?"] * len(items))


def ranked(scores, keys):
    pairs = sorted(zip(keys, (float(x) for x in scores)), key=lambda p: (-p[1], p[0]))
    # A zero semantic/lexical score is an available candidate. Keep it rather
    # than silently changing the retrieval denominator for one arm.
    return pairs[:MAX_RANKED]


class Sparse:
    def __init__(self, evidence):
        self.evidence = evidence
        self.models = {}

    def search(self, request):
        from sklearn.feature_extraction.text import TfidfVectorizer
        days = tuple(sorted(request["dates"]))
        pool = self.evidence.pool(request)
        if not pool:
            return []
        if days not in self.models:
            atoms = [a for a in self.evidence.atoms.values() if a.date in days]
            index = {a.key: i for i, a in enumerate(atoms)}
            # Fit on the entire eligible-date corpus only. No question or reference text enters fit.
            model = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, norm="l2")
            matrix = model.fit_transform(rank_text(a) for a in atoms)
            self.models[days] = (model, matrix, index)
        model, matrix, index = self.models[days]
        query = model.transform([request["question"]])
        result = matrix[[index[a.key] for a in pool]] @ query.T
        return ranked(result.toarray().ravel(), [a.key for a in pool])


class Dense:
    """Reuse the project's exact CPU MiniLM loader. Batch only a bounded, exact pool.

    To prepare all strings in a separate authorized run, set max_new_texts to the
    size of the intended universe. No pool is silently shortened.
    """
    def __init__(self, evidence, *, max_new_texts=256, encoder=None):
        self.evidence = evidence
        self.max_new_texts = max_new_texts
        self.encoder = encoder
        self.cache = {}

    def load(self):
        sys.path.insert(0, str(ROOT))
        from full_cohort_graphrag.semantic_v1.ranking import LocalQueryEncoder
        from full_cohort_graphrag.semantic_v1.identity import FEATURE_SHA
        from corpus import sha
        manifest = ROOT / FEATURES / "manifest.json"
        require(sha(manifest) == FEATURE_SHA, "Unverified encoder specification")
        spec = read_json(manifest)["encoder"]
        require((spec["model"], spec["revision"]) == (MODEL, MODEL_REVISION), "Wrong encoder")
        return LocalQueryEncoder(spec)

    def search(self, request):
        pool = self.evidence.pool(request)
        if not pool:
            return []
        texts = [rank_text(a) for a in pool]
        missing = list(dict.fromkeys(t for t in texts if t not in self.cache))
        if len(missing) > self.max_new_texts:
            raise DenseUnavailable(f"DENSE_UNPREPARED_POOL: {len(missing)} uncached texts exceed {self.max_new_texts}")
        import numpy as np
        import torch

        if self.encoder is None:
            self.encoder = self.load()
        for offset in range(0, len(missing), 32):
            batch = missing[offset:offset + 32]
            # The model's verified native 256-token limit applies to evidence.
            # Canonical evidence and rendered values remain complete.
            with torch.inference_mode():
                vecs = self.encoder.model.encode(batch, batch_size=32, device="cpu",
                                                 convert_to_numpy=True, normalize_embeddings=True,
                                                 show_progress_bar=False)
            require(vecs.shape == (len(batch), 384) and np.isfinite(vecs).all()
                    and np.allclose(np.linalg.norm(vecs, axis=1), 1, atol=1e-5), "Invalid evidence vectors")
            self.cache.update(zip(batch, vecs))
        query = self.encoder.encode(request["question"])
        return ranked(np.stack([self.cache[t] for t in texts]) @ query, [a.key for a in pool])


def expand(evidence, sparse, request):
    seeds = sparse[:SEEDS]
    ordered = list(seeds)
    seen = {key for key, _ in seeds}
    owners_seen = set()
    visits = added = 0
    # Virtual trial anchor plus original typed outgoing edges. No across-trial
    # expansion via shared labels and no temporal edges inferred from snapshots.
    for key, _ in seeds:
        if visits == MAX_EDGE_READS or added == MAX_EXPANDED:
            break
        a = evidence.atoms[key]
        if a.nct in owners_seen or a.date != SNAPSHOT:
            continue
        owners_seen.add(a.nct)
        for child in evidence.graph[a.nct]:
            if visits == MAX_EDGE_READS or added == MAX_EXPANDED:
                break
            visits += 1
            if child.key not in seen and usable(child, request):
                ordered.append((child.key, None))
                seen.add(child.key)
                added += 1
    ordered.extend((key, score) for key, score in sparse[SEEDS:] if key not in seen)
    return ordered[:MAX_RANKED], {"seed_ids": [key for key, _ in seeds],
                                  "edges_examined": visits, "expanded_ids": added}


def pack(evidence, raw):
    """Shared caps. Whole atom or no atom. Report all delivery drops by cause."""
    packed, owners, seen = [], set(), set()
    drops = defaultdict(int)
    characters = 0
    for key, _ in raw:
        a = evidence.atoms[key]
        # Use exact serialized JSON characters including provenance.
        size = len(json.dumps(a.record(), ensure_ascii=False, sort_keys=True))
        if key in seen:
            drops["duplicate"] += 1
            continue
        seen.add(key)
        if len(packed) >= MAX_EVIDENCE:
            drops["atom_cap"] += 1
        elif a.nct not in owners and len(owners) >= MAX_CANDIDATES:
            drops["candidate_cap"] += 1
        elif characters + size > MAX_CHARACTERS:
            drops["character_cap"] += 1
        else:
            packed.append(a)
            owners.add(a.nct)
            characters += size
    return packed, dict(drops), characters


def shared_gate(question):
    q = norm(question)
    if re.search(r"\b(improve|prevent|superior|all-cause mortality|observed adverse-event|attributed to treatment)\b", q):
        return "UNSUPPORTED_PREMISE"
    patterns = (
        r"^what is the (registered|lead sponsor|submitted condition) ",
        r"^what is the (lead sponsor|submitted condition) for ",
        r"^for nct.*\b(list|give)\b",
        r"^list the registered planned outcomes",
        r"^what registry status was recorded .*aact archive observations",
        r"^in the frozen cohort, which trials have the exact submitted condition",
    )
    # Narrow shared grammar, with clarification for out-of-grammar requests.
    return "" if any(re.search(p, q) for p in patterns) else "CLARIFY"


def answer(packed, request):
    """Shared backend-independent policy. Fact citations can only point into packed rows."""
    require(all(usable(a, request) for a in packed), "Packed evidence violates scope")
    gate = shared_gate(request["question"])
    if gate:
        return {"status": "CLARIFY" if gate == "CLARIFY" else "ABSTAIN",
                "reason": gate, "claims": [],
                "notes": ["The requested interpretation needs clarification or evidence outside this scope."]}
    required = request["facets"]
    exact = {(a.nct, a.date, a.field, norm(a.values[0])) for a in packed}
    relevant = [a for a in packed if all((a.nct, a.date, field, term) in exact
                 for field, term in required.items()) and
                (a.field not in required or norm(a.values[0]) == required[a.field])]
    if not relevant:
        return {"status": "ABSTAIN", "reason": "NO_SUPPORTED_EVIDENCE_IN_DELIVERY", "claims": [],
                "notes": ["No supporting evidence was delivered for the requested scope."]}
    found = {(a.nct, a.date, a.field) for a in relevant}
    unresolved = [(nct, date, field) for nct in request["ids"] for date in request["dates"]
                  for field in request["fields"] if (nct, date, field) not in found]
    notes = []
    if unresolved:
        notes.append("Requested fields without delivered evidence: " +
                     "; ".join("/".join(v) for v in unresolved))
    if request["listed"]:
        notes.append("This lists retrieved evidence only. Exhaustive coverage is unverified.")
    if any(a.field == "planned_outcome" for a in relevant):
        notes.append(OUTCOME_NOTICE)
    parts = []
    for a in relevant:
        text = a.text()
        if a.field == "planned_outcome" and not a.values[2]:
            text = text.rstrip(" |") + " | time frame not recorded in this row"
        parts.append({"nct": a.nct, "date": a.date, "field": a.field, "values": a.values,
                      "citation": a.key, "text": f"{a.nct} ({a.date}): {text} [{a.key}]",
                      "semantics": ("registered_planned_measure" if a.field == "planned_outcome" else
                                    "recorded_observation" if a.archive_id else "registered_field")})
    return {"status": "PARTIAL" if unresolved else "EVIDENCE_RETURNED", "reason": "",
            "claims": parts, "notes": notes}


def validate_answer(published, packed):
    """Structural delivery check, separate from independent faithfulness judgments."""
    by_key = {a.key: a for a in packed}
    for claim in published["claims"]:
        a = by_key.get(claim["citation"])
        require(a is not None and (a.nct, a.date, a.field, a.values) ==
                (claim["nct"], claim["date"], claim["field"], tuple(claim["values"])),
                "Claim/citation mismatch")
        require(a.field != "planned_outcome" or claim["semantics"] == "registered_planned_measure",
                "Planned-outcome confusion")
    return len(published["claims"])


class PilotEngine:
    def __init__(self, atoms, membership):
        self.evidence = StudyEvidence(atoms, membership)
        self.sparse = Sparse(self.evidence)
        self.dense = Dense(self.evidence)

    def run(self, arm, request):
        require(arm in ARMS, "Unknown method")
        require(set(request) == {"question", "fields", "ids", "facets", "dates", "listed"},
                "Only the approved request schema may enter retrieval")
        require(set(request["facets"]) <= set(request["fields"]) <= set(FIELD_LABEL) and
                all(re.fullmatch(r"NCT[0-9]{8}", n) for n in request["ids"]) and
                len(request["ids"]) <= MAX_CANDIDATES and 0 < len(request["dates"]) <= 2 and
                all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) for d in request["dates"]) and
                (("recorded_status" not in request["fields"] and request["dates"] == [SNAPSHOT]) or
                 (request["fields"] == ["recorded_status"] and SNAPSHOT not in request["dates"])),
                "Invalid request scope")
        start = perf_counter()
        stats = {"seed_ids": [], "edges_examined": 0, "expanded_ids": 0}
        evidence = self.evidence
        absent = request["ids"] and not any(n in evidence.membership for n in request["ids"])
        if shared_gate(request["question"]) or absent:
            raw = []
        elif arm == "structured":
            raw = evidence.structured(request)
        elif arm == "dense":
            try:
                raw = self.dense.search(request)
            except DenseUnavailable as exc:
                return {"arm": arm, "execution_status": "BLOCKED", "reason": str(exc),
                        "retrieval_seconds": perf_counter() - start, "answer": None}
        else:
            raw = self.sparse.search(request)
            if arm == "graph":
                raw, stats = expand(evidence, raw, request)
        packed, drops, characters = pack(evidence, raw)
        retrieval = perf_counter() - start
        start = perf_counter()
        published = answer(packed, request)
        if absent and published["reason"] == "NO_SUPPORTED_EVIDENCE_IN_DELIVERY":
            published["reason"] = "NCT_ABSENT_FROM_FROZEN_COHORT"
            published["notes"] = ["No requested NCT ID appears in the frozen cohort roster."]
        checked = validate_answer(published, packed)
        return {"arm": arm, "execution_status": "EXECUTED", "request": request,
                "ranked": raw, "packed": [a.record() for a in packed], "answer": published,
                "retrieval_seconds": retrieval, "answer_seconds": perf_counter() - start,
                "evidence_count": len(packed), "packing_characters": characters, "drops": drops,
                "traversal": stats, "citation_bindings_checked": checked}
