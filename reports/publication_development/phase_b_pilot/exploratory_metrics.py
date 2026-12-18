"""Exploratory score calculations for caller-supplied evidence and labels."""
from collections import defaultdict
from itertools import product
import json
from math import ceil
from statistics import mean, median

from corpus import FIELD_LABEL, require
from metrics import operational_metrics, ratio, retrieval_metrics

K = (1, 5, 10)
NOT_SCORED = "NOT_SCORED"
LABEL_STATUS = "PROVISIONAL_AI_ASSISTED_NOT_INDEPENDENTLY_ADJUDICATED"


def slot(atom):
    return f"{atom.nct}|{atom.date}|{atom.field}|{atom.key}"


def support_groups(rows, request):
    """Literal enumeration needs each source record. Entity joins need all predicates."""
    if not request["facets"]:
        return {slot(a): [[a.key]] for a in rows}
    by_nct = defaultdict(list)
    for a in rows:
        by_nct[a.nct].append(a)
    result = {}
    for nct, atoms in sorted(by_nct.items()):
        proofs = [[a.key for a in atoms if a.field == field]
                  for field in sorted(request["facets"])]
        for sponsor in (a for a in atoms if a.field == "lead_sponsor"):
            result[slot(sponsor)] = [list(combo) + [sponsor.key] for combo in product(*proofs)]
    return result


def supported(groups, evidence):
    return {label for label, alternatives in groups.items()
            if any(set(group) <= evidence for group in alternatives)}


def claim_check(claim, atoms, packed):
    """Check published typed records against the independent source projection."""
    a = atoms.get(claim.get("citation"))
    nct_date_field_ok = a is not None and (claim.get("nct"), claim.get("date"), claim.get("field")) == (
        a.nct, a.date, a.field)
    if not nct_date_field_ok or a.key not in packed:
        return "CITATION_MISMATCH"
    if tuple(claim.get("values", ())) != a.values:
        return "SOURCE_VALUE_CONTRADICTION"
    kind = ("registered_planned_measure" if a.field == "planned_outcome" else
            "recorded_observation" if a.archive_id else "registered_field")
    if claim.get("semantics") != kind:
        return "SEMANTICS_MISMATCH"
    value = " | ".join(a.values)
    if a.field == "planned_outcome" and not a.values[2]:
        value = " | ".join(a.values[:2]) + " | time frame not recorded in this row"
    exact_text = f"{a.nct} ({a.date}): {FIELD_LABEL[a.field]} | {value} [{a.key}]"
    return "SOURCE_BOUND" if claim.get("text") == exact_text else "RENDERED_TEXT_MISMATCH"


def field_coverage(ref, atoms, keys):
    """Every needed record in a slot, with exact predicate duplicates as OR."""
    slots = defaultdict(set)
    for key in ref["exact_relevance_ids"]:
        a = atoms[key]
        slots[a.nct, a.date, a.field].add(key)
    got = 0
    join = ref["category"] == "relationship"
    for (_, _, field), required in slots.items():
        alternatives = join and field in ("submitted_condition", "intervention")
        if (bool(required & keys) if alternatives else required <= keys):
            got += 1
    return ratio(got, len(slots))


def score_trace(trace, ref, atoms):
    group = ref["support_sets"]
    existing = trace["execution_status"] == "EXECUTED"
    packed = trace.get("packed", [])
    raw = [atoms[key].record() for key, _ in trace.get("ranked", [])]
    pkeys = {r["key"] for r in packed}
    for row in packed:
        require(row == json.loads(json.dumps(atoms[row["key"]].record())), "Packed atom differs from frozen evidence")
    require(pkeys <= {r["key"] for r in raw}, "Packed atom absent from raw ranking")
    answer = trace.get("answer") or {}
    claims = answer.get("claims", [])
    checks = [claim_check(c, atoms, pkeys) for c in claims]
    bound = {c["citation"] for c, status in zip(claims, checks) if status == "SOURCE_BOUND"}
    completed = supported(group, pkeys)
    answer_complete = (existing and answer["status"] == "EVIDENCE_RETURNED"
                       and all(x == "SOURCE_BOUND" for x in checks)
                       and supported(group, bound) == set(group)) if ref["complete_answer_eligible"] else None
    abstention = answer.get("status") == "ABSTAIN"
    appropriate = (existing and abstention and not claims and answer.get("reason") ==
                   ("NCT_ABSENT_FROM_FROZEN_COHORT" if ref["proposed_answerability"] == "ABSENT_NCT" else
                    "UNSUPPORTED_PREMISE")) if ref["proposed_answerability"] in ("ABSENT_NCT", "UNSUPPORTED") else None
    unnecessary = (existing and answer.get("status") in ("ABSTAIN", "CLARIFY")
                   if ref["complete_answer_eligible"] else None)
    out = dict(question_id=trace["question_id"], category=ref["category"], method=trace["arm"],
               config_id=trace["config_id"], annotation_status=LABEL_STATUS, execution_status=trace["execution_status"],
               evidence_eligible=bool(group), evidence_exclusion=ref["evidence_exclusion"],
               complete_answer_eligible=ref["complete_answer_eligible"],
               abstention_reference_eligible=ref["abstention_eligible"],
               answerability_proposal=ref["proposed_answerability"],
               response_status=answer.get("status"), response_reason=answer.get("reason") or trace.get("reason"),
               abstained=abstention if existing else None, complete_evidence=(completed == set(group) if group else None),
               complete_supported_answer=answer_complete, appropriate_abstention=appropriate,
               unnecessary_abstention=unnecessary,
               partial_disclosed=(answer.get("status") == "PARTIAL" and bool(answer.get("notes"))
                                  if group and ref["proposed_answerability"] == "PARTIAL" else None),
               nct_exact_set=(set(r["nct"] for r in packed) == set(ref["known_ncts"]) if group else None),
               required_field_coverage=(field_coverage(ref, atoms, pkeys)["value"] if group else None),
               missing_required_propositions=(sorted(set(group) - completed) if group else NOT_SCORED),
               missing_required_support_alternatives=({label: [[key for key in g if key not in pkeys] for g in sets]
                                                        for label, sets in group.items() if label not in completed}
                                                       if group else NOT_SCORED),
               nct_ids=sorted({r["nct"] for r in packed}), raw_evidence_ranked=trace.get("ranked", []),
               packed_evidence_ranked=[r["key"] for r in packed], evidence_count=len(packed),
               deterministic_answer=answer, cited_evidence_ids=[c.get("citation") for c in claims],
               claim_source_checks=checks, claim_count=len(checks), source_bound_claim_count=checks.count("SOURCE_BOUND"),
               citation_mismatches=checks.count("CITATION_MISMATCH"),
               source_value_contradictions=checks.count("SOURCE_VALUE_CONTRADICTION"),
               unsupported_structured_claims=len(checks) - checks.count("SOURCE_BOUND"),
               planned_observed_semantics_errors=sum(s == "SEMANTICS_MISMATCH" and
                   c.get("field") == "planned_outcome" for c, s in zip(claims, checks)),
               independent_faithfulness=NOT_SCORED, retrieval_seconds=trace.get("retrieval_seconds"),
               answer_seconds=trace.get("answer_seconds"), wall_seconds=trace.get("wall_seconds"),
               edges_examined=trace.get("traversal", {}).get("edges_examined"),
               expanded_atoms=trace.get("traversal", {}).get("expanded_ids"),
               packing_characters=trace.get("packing_characters"), drop_counts=trace.get("drops", {}))
    for label, target in (("raw", raw), ("delivered", packed)):
        for k in K:
            scores = retrieval_metrics(target, group, ref["exact_relevance_ids"], ref["known_ncts"], k=k) if group else {}
            for metric in ("recall", "precision"):
                result = scores.get(f"{metric}_at_k", {})
                out[f"{label}_{metric}_at_{k}"] = result.get("value")
    return out


def aggregate(items, traces, label):
    metrics = operational_metrics(traces)
    executed = [r for r in items if r["execution_status"] == "EXECUTED"]
    ranking = [r for r in executed if r["evidence_count"] > 0 or r["evidence_eligible"]]
    sorted_seconds = sorted(r["retrieval_seconds"] for r in ranking)
    row = {"method": items[0]["method"], "category": label, "intended_n": len(items),
           "executed_n": len(executed), "evidence_eligible_n": sum(r["evidence_eligible"] for r in items),
           "complete_answer_eligible_n": sum(r["complete_answer_eligible"] for r in items),
           "clinical_or_absent_abstention_eligible_n": sum(r["appropriate_abstention"] is not None for r in items),
           "claim_count": sum(r["claim_count"] for r in items), "independent_faithfulness": NOT_SCORED}
    for f in ("complete_evidence", "complete_supported_answer", "appropriate_abstention", "unnecessary_abstention",
              "partial_disclosed", "nct_exact_set", "required_field_coverage",
              *(f"{s}_{m}_at_{k}" for s in ("raw", "delivered") for m in ("recall", "precision") for k in K)):
        valid = [r[f] for r in items if r[f] is not None]
        row[f"{f}_n"] = len(valid)
        row[f + ("_count" if valid and isinstance(valid[0], bool) else "_sum")] = sum(valid) if valid else None
        row[f] = mean(valid) if valid else NOT_SCORED
    # Assign consistent count/sum column names even in categories with no eligible cases.
    for f in ("complete_evidence", "complete_supported_answer", "appropriate_abstention",
              "unnecessary_abstention", "partial_disclosed", "nct_exact_set"):
        if f + "_sum" in row:
            row[f + "_count"] = row.pop(f + "_sum")
    for f in ("source_bound_claim_count", "citation_mismatches", "source_value_contradictions",
              "unsupported_structured_claims", "planned_observed_semantics_errors"):
        row[f] = sum(r[f] for r in items)
    row["source_bound_claim_rate"] = ratio(row["source_bound_claim_count"], row["claim_count"])["value"]
    row["automated_citation_binding_rate"] = ratio(row["claim_count"] - row["citation_mismatches"],
                                                  row["claim_count"])["value"]
    row["unsupported_structured_claim_rate"] = ratio(row["unsupported_structured_claims"], row["claim_count"])["value"]
    row["source_value_contradiction_rate"] = ratio(row["source_value_contradictions"], row["claim_count"])["value"]
    row["ranking_case_n"] = len(ranking)
    row["ranking_retrieval_median_seconds"] = (median(sorted_seconds) if sorted_seconds else None)
    row["ranking_retrieval_p95_seconds"] = (sorted_seconds[ceil(.95*len(sorted_seconds))-1]
                                            if sorted_seconds else None)
    for f in ("retrieval_seconds", "answer_seconds", "evidence_count", "edges_examined", "expanded_atoms"):
        for key, value in metrics[f].items():
            row[f"{f}_{key}"] = value
    return row
