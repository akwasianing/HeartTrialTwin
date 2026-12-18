"""Pure scorers. Registry questions require locked, independently judged references."""
from collections import Counter
from math import ceil
from statistics import median


def ratio(numerator, denominator):
    return {"value": numerator / denominator if denominator else None,
            "numerator": numerator, "denominator": denominator}


def retrieval_metrics(delivered, targets, relevant, known_ncts, *, k):
    """targets: required proposition -> OR alternatives of AND evidence keys."""
    if type(k) is not int or k <= 0:
        raise ValueError("K must be a positive integer")
    if any(not alternatives or any(not group for group in alternatives)
           for alternatives in targets.values()):
        raise ValueError("Invalid empty support set")
    seen = {}
    for atom in delivered:
        seen.setdefault(atom["key"], atom)
    top = list(seen.values())[:k]
    keys = {a["key"] for a in top}
    complete = {label for label, alternatives in targets.items()
                if any(set(group) <= keys for group in alternatives)}
    fields = {label.rsplit("|", 1)[0] for label in targets}
    covered_fields = {f for f in fields if all(label in complete for label in targets
                                             if label.rsplit("|", 1)[0] == f)}
    ncts = {a["nct"] for a in top}
    expected_ncts = set(known_ncts)
    return {
        "recall_at_k": ratio(len(complete), len(targets)),
        "precision_at_k": ratio(len(keys & set(relevant)), len(keys)) if relevant is not None else None,
        "required_field_coverage": ratio(len(covered_fields), len(fields)),
        "nct_precision": ratio(len(ncts & expected_ncts), len(ncts)),
        "nct_recall": ratio(len(ncts & expected_ncts), len(expected_ncts)),
        "nct_exact_set": ncts == expected_ncts,
        "complete_evidence": complete == set(targets) if targets else None,
    }


def answer_metrics(published, judgments, required, expected, *, adjudication_status):
    """One human judgment per atomic published claim, with exact citation decisions."""
    if adjudication_status != "INDEPENDENTLY_ADJUDICATED_LOCKED":
        raise ValueError("Scientific score unavailable without locked independent adjudication")
    if len(judgments) != len(published["claims"]):
        raise ValueError("One independent judgment per published claim is required")
    allowed = {"supported", "contradicted", "unsupported", "unjudgeable"}
    if expected not in {"ANSWERABLE", "PARTIAL", "ABSENT_NCT", "UNSUPPORTED", "AMBIGUOUS"}:
        raise ValueError("Unknown adjudicated answerability")
    if any(j["support"] not in allowed or type(j["citation_correct"]) is not bool
           or type(j["planned_observed_error"]) is not bool for j in judgments):
        raise ValueError("Invalid claim judgment")
    counts = Counter(j["support"] for j in judgments)
    support_with_citation = [j for j in judgments if j["support"] == "supported" and j["citation_correct"]]
    accepted = {target for j in support_with_citation for target in j["required_propositions"]}
    citations = sum(bool(c.get("citation")) for c in published["claims"])
    if any(j["citation_correct"] and not c.get("citation") for c, j in zip(published["claims"], judgments)):
        raise ValueError("Missing citation judged correct")
    status = published["status"]
    n = len(judgments)
    confusion = sum(j["planned_observed_error"] for j in judgments)
    abstention_appropriate = (
        (status == "CLARIFY" and n == 0) if expected == "AMBIGUOUS" else
        (status == "ABSTAIN" and n == 0) if expected in {"ABSENT_NCT", "UNSUPPORTED"} else None
    )
    cited = sum(j["citation_correct"] for j in judgments)
    return {
        "claims_supported_by_cited_evidence": ratio(len(support_with_citation), n),
        "unsupported_claim_rate": ratio(counts["unsupported"], n),
        "contradictions": counts["contradicted"],
        "unjudgeable": counts["unjudgeable"],
        "citation_correctness": ratio(cited, citations),
        "citation_coverage": ratio(cited, n),
        "planned_observed_confusion": confusion,
        "appropriate_abstention": abstention_appropriate,
        "inappropriate_abstention": status in {"ABSTAIN", "CLARIFY"} if expected == "ANSWERABLE" else None,
        "partial_disclosed": (status == "PARTIAL" and bool(published.get("notes"))) if expected == "PARTIAL" else None,
        "complete_supported_answer": (
            bool(required) and set(required) <= accepted and len(support_with_citation) == n
            and not confusion and status == "EVIDENCE_RETURNED"
        ) if expected == "ANSWERABLE" else None,
    }


def operational_metrics(traces):
    samples = [t for t in traces if t["execution_status"] == "EXECUTED"]

    def describe(values):
        values = sorted(values)
        return {"n": len(values), "median": median(values) if values else None,
                "p95_nearest_rank": values[ceil(.95 * len(values)) - 1] if values else None}

    return {"execution_counts": dict(Counter(t["execution_status"] for t in traces)),
            **{k: describe([t[k] for t in samples])
               for k in ("retrieval_seconds", "answer_seconds", "evidence_count")},
            "edges_examined": describe([t["traversal"]["edges_examined"] for t in samples]),
            "expanded_atoms": describe([t["traversal"]["expanded_ids"] for t in samples])}
