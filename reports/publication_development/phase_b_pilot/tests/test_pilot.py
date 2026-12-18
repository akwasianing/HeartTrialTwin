import unittest

from corpus import Atom, SNAPSHOT, STATUS
import engine as e
from metrics import answer_metrics, operational_metrics, retrieval_metrics

N = "NCT00000001"
M = "NCT00000002"


def atom(key, field="phase", nct=N, date=SNAPSHOT, values=("Phase 3",), rel=""):
    return Atom(key, nct, field, date, "fixture/source", key, values, rel)


def request(text=f"What is the registered phase for {N}?", fields=("phase",), ids=(N,),
            dates=(SNAPSHOT,), listed=False, facets=None):
    return dict(question=text, fields=list(fields), ids=list(ids), dates=list(dates),
                listed=listed, facets=facets or {})


class Metrics(unittest.TestCase):
    def test_rank_metrics_with_duplicate_and_multirow_support(self):
        packed = [a.record() for a in (atom("x"), atom("x"), atom("z", nct=M), atom("y"))]
        targets = {f"{N}|phase|p": [["x", "y"], ["equivalent"]], f"{N}|sponsor|p": [["x"]]}
        a = retrieval_metrics(packed, targets, {"x", "y"}, [N], k=2)
        self.assertEqual(a["recall_at_k"]["value"], .5)
        self.assertEqual(a["precision_at_k"]["value"], .5)
        self.assertEqual(a["required_field_coverage"]["value"], .5)
        self.assertEqual(a["nct_precision"]["value"], .5)
        self.assertEqual(a["nct_recall"]["value"], 1)
        self.assertFalse(a["complete_evidence"])
        b = retrieval_metrics(packed, targets, {"x", "y"}, [N], k=3)
        self.assertTrue(b["complete_evidence"])
        self.assertAlmostEqual(b["precision_at_k"]["value"], 2/3)

    def test_alternative_source_can_support_proposition(self):
        got = retrieval_metrics([atom("alt").record()], {"n|field|p": [["a", "b"], ["alt"]]},
                                {"alt"}, [N], k=1)
        self.assertTrue(got["complete_evidence"])

    def test_undefined_and_zero_denominators(self):
        a = retrieval_metrics([], {"x|phase|p": [["x"]]}, {"x"}, [N], k=1)
        self.assertEqual(a["recall_at_k"]["value"], 0)
        self.assertIsNone(a["precision_at_k"]["value"])
        self.assertFalse(a["nct_exact_set"])
        b = retrieval_metrics([], {}, None, [], k=1)
        self.assertIsNone(b["complete_evidence"])
        self.assertIsNone(b["precision_at_k"])
        self.assertTrue(b["nct_exact_set"])
        with self.assertRaises(ValueError):
            retrieval_metrics([], {"x|phase|p": [[]]}, set(), [], k=1)

    def test_answer_gate(self):
        with self.assertRaisesRegex(ValueError, "locked independent"):
            answer_metrics({"claims": []}, [], [], "UNSUPPORTED", adjudication_status=STATUS)

    def test_claim_error_and_correctness_denominators(self):
        answer = {"claims": [{"citation": "x"}, {"citation": "y"}, {}], "status": "EVIDENCE_RETURNED"}
        judgments = [
            {"support": "supported", "citation_correct": True, "planned_observed_error": False,
             "required_propositions": ["p"]},
            {"support": "contradicted", "citation_correct": False, "planned_observed_error": True,
             "required_propositions": []},
            {"support": "unsupported", "citation_correct": False, "planned_observed_error": False,
             "required_propositions": []},
        ]
        m = answer_metrics(answer, judgments, ["p"], "ANSWERABLE",
                           adjudication_status="INDEPENDENTLY_ADJUDICATED_LOCKED")
        self.assertAlmostEqual(m["claims_supported_by_cited_evidence"]["value"], 1/3)
        self.assertAlmostEqual(m["unsupported_claim_rate"]["value"], 1/3)
        self.assertEqual(m["citation_correctness"]["value"], .5)
        self.assertEqual(m["contradictions"], 1)
        self.assertEqual(m["planned_observed_confusion"], 1)
        self.assertFalse(m["complete_supported_answer"])

    def test_abstention_and_empty_claims(self):
        kw = {"adjudication_status": "INDEPENDENTLY_ADJUDICATED_LOCKED"}
        reply = {"claims": [], "status": "ABSTAIN"}
        a = answer_metrics(reply, [], [], "UNSUPPORTED", **kw)
        self.assertTrue(a["appropriate_abstention"])
        self.assertIsNone(a["unsupported_claim_rate"]["value"])
        self.assertTrue(answer_metrics(reply, [], ["p"], "ANSWERABLE", **kw)["inappropriate_abstention"])

    def test_operational_repeats_and_blocking(self):
        rows = [{"execution_status": "EXECUTED", "retrieval_seconds": n, "answer_seconds": 0.1,
                 "evidence_count": 2, "traversal": {"edges_examined": n, "expanded_ids": 0}} for n in [1, 2, 9]]
        rows.append({"execution_status": "BLOCKED"})
        got = operational_metrics(rows)
        self.assertEqual(got["retrieval_seconds"], {"n": 3, "median": 2, "p95_nearest_rank": 9})
        self.assertEqual(got["execution_counts"]["BLOCKED"], 1)


class Policy(unittest.TestCase):
    def test_structured_typed_conjunction_and_citation(self):
        values = [atom("x", "submitted_condition", values=("Heart failure",), rel="HAS_SUBMITTED_CONDITION"),
                  atom("y", "intervention", values=("Drug A",), rel="HAS_INTERVENTION"),
                  atom("z", "lead_sponsor", values=("Site A",)),
                  atom("u", "lead_sponsor", nct=M, values=("Site B",))]
        r = request('In the frozen cohort, which trials have the exact submitted condition "heart failure"?',
                    fields=["submitted_condition", "intervention", "lead_sponsor"], ids=[],
                    facets={"submitted_condition": "heart failure", "intervention": "drug a"})
        result = e.PilotEngine({a.key: a for a in values}, {N, M}).run("structured", r)
        self.assertEqual({a["nct"] for a in result["answer"]["claims"]}, {N})
        self.assertEqual(result["citation_bindings_checked"], 3)
        self.assertEqual(e.answer([values[2]], r)["status"], "ABSTAIN")

    def test_shared_guard_clarifies_and_rejects_unsupported_claim(self):
        r = request(f"Did {N} improve survival?")
        self.assertEqual(e.answer([atom("x")], r)["status"], "ABSTAIN")
        r = request(f"Who sponsored {N} and in what sense?")
        self.assertEqual(e.answer([atom("x")], r)["status"], "CLARIFY")

    def test_archive_cutoff(self):
        a = atom("future", "recorded_status", date="2022-01-02")
        r = request(f"What registry status was recorded for {N} in the 2022-01-01 AACT archive observations?",
                    fields=["recorded_status"], dates=["2022-01-01"])
        with self.assertRaisesRegex(ValueError, "scope"):
            e.answer([a], r)
        self.assertEqual(e.StudyEvidence({a.key: a}, {N}).structured(r), [])

    def test_partial_and_planned_semantics(self):
        a = atom("o", "planned_outcome", values=("Walk", "primary", ""))
        r = request(f"For {N}, list the registered planned outcomes and phase.",
                    fields=["planned_outcome", "phase"], listed=True)
        out = e.answer([a], r)
        self.assertEqual(out["status"], "PARTIAL")
        self.assertIn(e.OUTCOME_NOTICE, out["notes"])
        self.assertIn("time frame not recorded", out["claims"][0]["text"])
        out["claims"][0]["nct"] = M
        with self.assertRaisesRegex(ValueError, "mismatch"):
            e.validate_answer(out, [a])

    def test_graph_uses_only_typed_same_trial_edges_with_read_cap(self):
        children = [atom(f"node:{i:03}", "intervention", values=("A", "drug"), rel="HAS_INTERVENTION")
                    for i in range(70)]
        other = atom("else", "intervention", nct=M, rel="HAS_INTERVENTION")
        seeds = [atom("seed", "phase")]
        graph = e.StudyEvidence({a.key: a for a in children + seeds + [other]}, {N, M})
        r = request(fields=["phase", "intervention"])
        ranking, stats = e.expand(graph, [("seed", 1.0)], r)
        self.assertEqual(stats["seed_ids"], ["seed"])
        self.assertEqual(stats["expanded_ids"], e.MAX_EXPANDED)
        self.assertLessEqual(stats["edges_examined"], e.MAX_EDGE_READS)
        self.assertNotIn("else", {a for a, _ in ranking})

    def test_shared_budget_and_missing_scope(self):
        atoms = [atom(f"key_{i}") for i in range(80)]
        store = e.StudyEvidence({a.key: a for a in atoms}, {N})
        packed, dropped, _ = e.pack(store, [(a.key, None) for a in atoms])
        self.assertEqual(len(packed), e.MAX_EVIDENCE)
        self.assertEqual(dropped["atom_cap"], 80 - e.MAX_EVIDENCE)
        result = e.PilotEngine({}, {N}).run("sparse", request(ids=[M]))
        self.assertEqual(result["answer"]["reason"], "NCT_ABSENT_FROM_FROZEN_COHORT")

    def test_dense_blocks_without_truncating_pool(self):
        a = atom("x")
        d = e.Dense(e.StudyEvidence({a.key: a}, {N}), max_new_texts=0)
        with self.assertRaisesRegex(e.DenseUnavailable, "DENSE_UNPREPARED_POOL"):
            d.search(request())

    def test_invalid_schema_cannot_supply_gold(self):
        r = request()
        r["gold_ids"] = ["fake"]
        with self.assertRaisesRegex(ValueError, "approved request schema"):
            e.PilotEngine({}, {N}).run("structured", r)
