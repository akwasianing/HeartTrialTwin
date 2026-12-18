import unittest

from corpus import Atom
from engine import answer
from exploratory_metrics import claim_check, field_coverage, support_groups, supported
from metrics import answer_metrics, retrieval_metrics

NCT, DATE = "NCT00000001", "2026-09-05"


def atom(k, field, val):
    return Atom(k, NCT, field, DATE, "test", k, (val,))


class ExploratoryMetrics(unittest.TestCase):
    def test_join_requires_condition_and_sponsor_and_one_intervention(self):
        rows = [atom("c", "submitted_condition", "HF"), atom("i1", "intervention", "A"),
                atom("i2", "intervention", "A"), atom("s", "lead_sponsor", "Sponsor")]
        req = {"facets": {"submitted_condition": "hf", "intervention": "a"}}
        groups = support_groups(rows, req)
        self.assertEqual(list(groups.values()), [[["i1", "c", "s"], ["i2", "c", "s"]]])
        self.assertEqual(supported(groups, {"s", "i2"}), set())
        self.assertEqual(supported(groups, {"c", "i2", "s"}), set(groups))
        pulled = [r.record() for r in (rows[0], rows[2], rows[3])]
        self.assertEqual(retrieval_metrics(pulled, groups, ["c", "i1", "i2", "s"], [NCT], k=2)["recall_at_k"]["value"], 0)
        self.assertEqual(retrieval_metrics(pulled, groups, ["c", "i1", "i2", "s"], [NCT], k=3)["recall_at_k"]["value"], 1)
        self.assertAlmostEqual(field_coverage({"category": "relationship", "exact_relevance_ids":
            [x.key for x in rows]}, {r.key: r for r in rows}, {"c", "i1"})["value"], 2/3)

    def test_whole_list_is_not_single_alternative(self):
        rows = [atom("p1", "planned_outcome", "A"), atom("p2", "planned_outcome", "B")]
        groups = support_groups(rows, {"facets": {}})
        self.assertEqual(len(groups), 2)
        self.assertEqual(len(supported(groups, {"p2"})), 1)

    def test_structural_check_rejects_citation_changed_value_and_text(self):
        a = atom("x", "phase", "PHASE2")
        q = {"question": f"What is the registered phase for {NCT}?", "ids": [NCT],
             "fields": ["phase"], "facets": {}, "dates": [DATE], "listed": False}
        claim = answer([a], q)["claims"][0]
        self.assertEqual(claim_check(claim, {"x": a}, {"x"}), "SOURCE_BOUND")
        self.assertEqual(claim_check(claim, {"x": a}, set()), "CITATION_MISMATCH")
        self.assertEqual(claim_check(dict(claim, values=["PHASE4"]), {"x": a}, {"x"}), "SOURCE_VALUE_CONTRADICTION")
        self.assertEqual(claim_check(dict(claim, text="unsupported"), {"x": a}, {"x"}), "RENDERED_TEXT_MISMATCH")

    def test_independent_score_gate_remains(self):
        with self.assertRaisesRegex(ValueError, "locked independent"):
            answer_metrics({"claims": []}, [], [], "UNSUPPORTED",
                           adjudication_status="PROVISIONAL_AI_ASSISTED_NOT_INDEPENDENTLY_ADJUDICATED")


if __name__ == "__main__":
    unittest.main()
